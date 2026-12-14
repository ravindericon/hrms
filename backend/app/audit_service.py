"""Audit-attendance engine: trigger -> notify (outbox) -> respond / time out. Every request is persisted
and logged regardless of outcome; non-response is a compliance record (`timed_out`), never null.

Offline response policy (documented in docs/audit-attendance.md):
  * A response is judged on the DEVICE capture time (`captured_at`) vs `respond_by`, but the server also
    bounds how late it may arrive (`audit_offline_grace_minutes`) so a tampered clock can't buy unlimited time.
  * If the window already expired and the sweeper marked the request `timed_out`, a genuine offline response
    captured before the deadline and synced within the grace period upgrades it to verified/non_compliant.
"""
import logging
import random
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.orm import Session

from app import biometric, settings_service
from app.audit import write_log
from app.models import AuditAttendanceRequest, Notification, Staff, Station

logger = logging.getLogger("hrms.audit_attendance")


class AuditError(Exception):
    def __init__(self, msg: str, status: int = 400):
        super().__init__(msg)
        self.status = status


class Dispatcher:
    """Notification dispatch abstraction. Phase 1 = outbox rows; Phase 2 adds FCM/APNs + kiosk buzzer pollers."""

    def send(self, db: Session, audit: AuditAttendanceRequest, channel: str) -> None:
        db.add(Notification(station_id=audit.station_id, staff_id=audit.staff_id, channel=channel, kind="audit_attendance",
                            payload={"audit_id": str(audit.id), "respond_by": audit.respond_by.isoformat()}))


dispatcher: Dispatcher = Dispatcher()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def trigger(db: Session, staff: Staff, source: str, actor: str, reason: str | None = None) -> AuditAttendanceRequest:
    station = db.get(Station, staff.station_id)
    if staff.status != "active":
        raise AuditError("Only active staff can be audited", 409)
    pending = db.query(AuditAttendanceRequest).filter(AuditAttendanceRequest.staff_id == staff.id,
                                                      AuditAttendanceRequest.response_status == "pending").first()
    if pending:
        raise AuditError("An audit request is already pending for this staff", 409)
    now = _now()
    window = int(settings_service.get(db, "audit_response_window_minutes", station))
    channel = settings_service.get(db, "audit_alert_channel", station)
    req = AuditAttendanceRequest(staff_id=staff.id, station_id=staff.station_id, triggered_at=now, notified_at=now,
                                 respond_by=now + timedelta(minutes=window), alert_channel=channel,
                                 trigger_source=source, triggered_by=uuid.UUID(actor) if _is_uuid(actor) else None, note=reason)
    db.add(req)
    db.flush()
    for ch in (["push", "kiosk_buzzer"] if channel == "both" else [channel]):
        dispatcher.send(db, req, ch)
    write_log(db, actor, "audit_trigger", "AuditAttendanceRequest", req.id, staff.station_id, reason,
              {"staff_id": str(staff.id), "source": source, "respond_by": req.respond_by.isoformat()})
    return req


def _is_uuid(v: str) -> bool:
    try:
        uuid.UUID(v)
        return True
    except ValueError:
        return False


def respond(db: Session, audit_id: uuid.UUID, client_uuid: uuid.UUID, embedding, captured_at: datetime | None,
            actor: str, offline: bool, dims: int | None = None, threshold: float | None = None,
            detail: dict | None = None) -> AuditAttendanceRequest:
    """`dims`/`threshold` let callers using the server face engine (user app, 512-d) override the device defaults."""
    req = db.query(AuditAttendanceRequest).filter(AuditAttendanceRequest.id == audit_id).with_for_update().first()
    if not req:
        raise AuditError("Invalid audit_id", 404)
    if req.response_client_uuid == client_uuid:
        return req  # idempotent retry
    station = db.get(Station, req.station_id)
    now = _now()
    cap = captured_at.astimezone(timezone.utc) if captured_at else now
    grace = timedelta(minutes=int(settings_service.get(db, "audit_offline_grace_minutes", station)))
    if cap > now + timedelta(minutes=int(settings_service.get(db, "max_clock_skew_minutes", station))):
        raise AuditError("captured_at is in the future", 422)

    upgrade = req.response_status == "timed_out" and req.responded_at is None
    if req.response_status != "pending" and not upgrade:
        raise AuditError("Audit request already resolved", 409)
    on_time = cap <= req.respond_by and (not offline and now <= req.respond_by + timedelta(minutes=1)
                                         or offline and now <= req.respond_by + grace)
    if upgrade and not (offline and on_time):
        raise AuditError("Response window has closed", 409)

    dims = dims or int(settings_service.get(db, "face_embedding_dims", station))
    try:
        score = biometric.verify(db, req.staff_id, embedding, dims)
    except ValueError as e:
        raise AuditError(str(e), 422)
    threshold = threshold or float(settings_service.get(db, "face_match_threshold", station))
    req.face_match_score = score if score is not None else 0.0
    req.responded_at, req.received_at, req.responded_offline = cap, now, offline
    req.response_client_uuid = client_uuid
    req.response_seconds = max(0.0, (cap - req.triggered_at).total_seconds())
    if not on_time:
        req.response_status = "timed_out"
        req.note = "late response"
    elif score is not None and score >= threshold:
        req.response_status = "verified"
    else:
        req.response_status = "non_compliant"
    write_log(db, actor, "audit_response", "AuditAttendanceRequest", req.id, req.station_id,
              detail={"status": req.response_status, "score": round(req.face_match_score, 4), "offline": offline,
                      "seconds": req.response_seconds, "upgraded_from_timeout": upgrade, **(detail or {})})
    return req


def sweep_timeouts(db: Session) -> int:
    now = _now()
    rows = db.query(AuditAttendanceRequest).filter(AuditAttendanceRequest.response_status == "pending",
                                                   AuditAttendanceRequest.respond_by < now).with_for_update(skip_locked=True).all()
    for r in rows:
        r.response_status = "timed_out"
        write_log(db, "system", "audit_timeout", "AuditAttendanceRequest", r.id, r.station_id,
                  reason="No response within window", detail={"staff_id": str(r.staff_id)})
    db.commit()
    return len(rows)


def on_duty_staff_ids(db: Session, station_id: uuid.UUID) -> list[uuid.UUID]:
    """Staff whose most recent accepted punch in the last 20h is an IN."""
    rows = db.execute(text("""
        SELECT staff_id FROM (
          SELECT DISTINCT ON (staff_id) staff_id, punch_type
          FROM attendance_events
          WHERE station_id = :sid AND status = 'accepted' AND captured_at_utc > now() - interval '20 hours'
          ORDER BY staff_id, captured_at_utc DESC) t WHERE punch_type = 'in'"""), {"sid": station_id}).all()
    return [r[0] for r in rows]


def run_scheduler_tick(db: Session, rng: random.Random | None = None) -> dict:
    """Random audit sampling per station policy. Safe to call repeatedly; honours min-gap and pending requests."""
    rng = rng or random.Random()
    triggered = 0
    for station in db.query(Station).filter(Station.status == "active").all():
        if not settings_service.get(db, "audit_enabled", station):
            continue
        prob = float(settings_service.get(db, "audit_probability_per_tick", station))
        gap = timedelta(minutes=int(settings_service.get(db, "audit_min_gap_minutes", station)))
        for sid in on_duty_staff_ids(db, station.id):
            if rng.random() >= prob:
                continue
            recent = db.query(AuditAttendanceRequest.id).filter(
                AuditAttendanceRequest.staff_id == sid, AuditAttendanceRequest.triggered_at > _now() - gap).first()
            if recent:
                continue
            staff = db.get(Staff, sid)
            if staff and staff.status == "active":
                trigger(db, staff, "scheduler", "system")
                triggered += 1
    db.commit()
    timed_out = sweep_timeouts(db)
    return {"triggered": triggered, "timed_out": timed_out}

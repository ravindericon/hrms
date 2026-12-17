"""Attendance ingestion. The server is the source of truth: it re-verifies face (against the encrypted
template) and geo-fence itself, and only *records* what the client claims."""
import logging
import uuid
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import biometric, geo, settings_service
from app.audit import write_log
from app.deps import Principal
from app.models import AttendanceEvent, Shift, ShiftAssignment, Staff, Station

logger = logging.getLogger("hrms.attendance")


class IngestError(Exception):
    """Validation failure for an event (invalid ids / payload). Not stored - nothing identifiable to attach to."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def log_attendance_event(station_id, staff_id, event_id, result: str) -> None:
    logger.info(f"[Station: {station_id}] Staff {staff_id} attendance {event_id} -> {result}")


def station_tz(station: Station) -> ZoneInfo:
    try:
        return ZoneInfo(station.timezone)
    except Exception:
        return ZoneInfo("Asia/Kolkata")


def _hhmm_to_min(s: str) -> int:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def resolve_shift(db: Session, staff: Staff, station: Station, local_dt: datetime, explicit: uuid.UUID | None):
    if explicit:
        sh = db.get(Shift, explicit)
        if not sh or sh.station_id != station.id:
            raise IngestError("shift_id does not belong to this station")
        return sh.id
    d = local_dt.date()
    # overnight shifts: a punch before the end of an overnight shift belongs to the previous day's assignment
    candidates = [d, d - timedelta(days=1)]
    assigns = (db.query(ShiftAssignment).filter(ShiftAssignment.staff_id == staff.id, ShiftAssignment.date.in_(candidates)).all())
    now_min = local_dt.hour * 60 + local_dt.minute
    for a in assigns:
        sh = db.get(Shift, a.shift_id)
        s, e = _hhmm_to_min(sh.start_time), _hhmm_to_min(sh.end_time)
        if e > s and a.date == d and s - 120 <= now_min <= e + 120:
            return sh.id
        if e <= s and ((a.date == d and now_min >= s - 120) or (a.date == d - timedelta(days=1) and now_min <= e + 120)):
            return sh.id
    if assigns:
        return next((a.shift_id for a in assigns if a.date == d), None)
    # no roster entry: fall back to the station shift whose window covers the punch time
    for sh in db.query(Shift).filter(Shift.station_id == station.id, Shift.status == "active").all():
        s, e = _hhmm_to_min(sh.start_time), _hhmm_to_min(sh.end_time)
        if (s <= now_min < e) or (e <= s and (now_min >= s or now_min < e)):
            return sh.id
    return None


def on_outdoor_duty(db: Session, staff_id, day) -> bool:
    """Approved outdoor-duty leave covering `day` (local date)."""
    from app.models import LeaveRequest
    return db.query(LeaveRequest).filter(LeaveRequest.staff_id == staff_id, LeaveRequest.leave_type == "outdoor_duty",
                                         LeaveRequest.status == "approved", LeaveRequest.start_date <= day,
                                         LeaveRequest.end_date >= day).first() is not None


def ingest_event(db: Session, p: Principal, payload: dict) -> dict:
    """payload keys: client_uuid, staff_id, station_id, punch_type, capture_method, captured_at (aware datetime),
    face_embedding, client_face_match_score?, gps_lat?, gps_lon?, gps_accuracy_m?, is_offline_captured?, shift_id?, device_id?"""
    client_uuid: uuid.UUID = payload["client_uuid"]

    existing = db.query(AttendanceEvent).filter(AttendanceEvent.client_uuid == client_uuid).first()
    if existing is not None:
        return _dup(p, existing)

    station = db.get(Station, payload["station_id"])
    if not station or not p.scope.allows_station(station.id):
        raise IngestError("Invalid station_id", 404)
    if station.status != "active":
        raise IngestError("Station is not active", 409)
    staff = db.get(Staff, payload["staff_id"])
    if not staff or staff.station_id != station.id:
        raise IngestError("Invalid staff_id for this station", 404)
    if p.scope.vendor_id and staff.vendor_id != p.scope.vendor_id:
        raise IngestError("Invalid staff_id for this station", 404)

    device_id = p.device.device_code if p.device else (payload.get("device_id") or f"user:{p.user.id}")
    method = payload["capture_method"]
    if p.device and p.device.kind != method:
        raise IngestError(f"Device of kind '{p.device.kind}' cannot submit '{method}' events", 403)

    now = datetime.now(timezone.utc)
    captured = payload["captured_at"]
    if captured.tzinfo is None:
        raise IngestError("captured_at must include a timezone offset")
    captured_utc = captured.astimezone(timezone.utc)
    skew = timedelta(minutes=settings_service.get(db, "max_clock_skew_minutes", station))
    if captured_utc > now + skew:
        raise IngestError("captured_at is in the future")
    local_dt = captured_utc.astimezone(station_tz(station)).replace(tzinfo=None)

    reject: str | None = None
    score = 0.0
    # internal callers (e.g. /api/me/punch, which embeds with the server face engine) pass their own model's dims/threshold
    dims = int(payload.get("face_dims") or settings_service.get(db, "face_embedding_dims", station))
    threshold = float(payload.get("face_threshold") or settings_service.get(db, "face_match_threshold", station))

    # ---- face: always verified server-side against the stored template ----
    try:
        s = biometric.verify(db, staff.id, payload["face_embedding"], dims)
    except ValueError as e:
        raise IngestError(str(e))
    if s is None:
        reject = "no_face_template"
    else:
        score = s
    passed = reject is None and score >= threshold
    if reject is None and not passed:
        reject = "face_mismatch"

    # ---- staff status gate (recorded, not dropped) ----
    if staff.status != "active":
        reject = reject if reject == "face_mismatch" else f"staff_{staff.status}"

    # ---- geo-fence: server-side, mandatory for mobile ----
    geo_ok: bool | None = None
    dist: float | None = None
    outdoor = False
    lat, lon = payload.get("gps_lat"), payload.get("gps_lon")
    if method == "mobile":
        if lat is None or lon is None:
            geo_ok = False
            reject = reject or "gps_missing"
        else:
            geo_ok, dist = geo.check_fence(station, lat, lon)
            max_acc = settings_service.get(db, "geo_max_accuracy_m", station)
            acc = payload.get("gps_accuracy_m")
            if acc is not None and acc > max_acc:
                geo_ok = False
                reject = reject or "gps_accuracy_poor"
            if not geo_ok and not (acc is not None and acc > max_acc) and on_outdoor_duty(db, staff.id, local_dt.date()):
                outdoor = True  # approved outdoor duty: GPS recorded, branch geo-fence not required
            elif not geo_ok:
                reject = reject or "outside_geofence"

    # device-integrity flags (e.g. mock GPS) are recorded as a rejection, never silently dropped
    if payload.get("forced_reject"):
        reject = reject or payload["forced_reject"]

    shift_id = resolve_shift(db, staff, station, local_dt, payload.get("shift_id"))
    is_offline = bool(payload.get("is_offline_captured"))
    event = AttendanceEvent(
        client_uuid=client_uuid, staff_id=staff.id, station_id=station.id, device_id=device_id,
        punch_type=payload["punch_type"], capture_method=method, captured_at_local=local_dt, captured_at_utc=captured_utc,
        received_at=now, synced_at=now if is_offline else None, gps_lat=lat, gps_lon=lon,
        gps_accuracy_m=payload.get("gps_accuracy_m"), geo_fence_result=geo_ok, geo_distance_m=dist,
        face_match_score=score, client_face_match_score=payload.get("client_face_match_score"),
        face_match_passed=passed, is_offline_captured=is_offline, shift_id=shift_id,
        status="rejected" if reject else "accepted", reject_reason=reject)
    try:
        with db.begin_nested():  # savepoint: a concurrent retry of the same client_uuid must not poison the txn
            db.add(event)
            db.flush()
    except IntegrityError:
        db.rollback()
        existing = db.query(AttendanceEvent).filter(AttendanceEvent.client_uuid == client_uuid).first()
        if existing:
            return _dup(p, existing)
        raise
    write_log(db, p.actor, "attendance_rejected" if reject else "attendance_capture", "AttendanceEvent", event.id,
              station.id, reason=reject, detail={"staff_id": str(staff.id), "method": method, "score": round(score, 4),
                                                  "geo": geo_ok, "offline": is_offline,
                                                  "outdoor_duty": outdoor})
    db.commit()
    log_attendance_event(station.id, staff.id, event.id, event.status + (f":{reject}" if reject else ""))
    return {"event_id": str(event.id), "client_uuid": str(client_uuid), "status": event.status, "duplicate": False,
            "reject_reason": reject, "face_match_score": round(score, 4), "face_match_passed": passed,
            "geo_fence_result": geo_ok, "outdoor_duty": outdoor, "shift_id": str(shift_id) if shift_id else None}


def _dup(p: Principal, existing: AttendanceEvent) -> dict:
    """Silent dedupe (not an error). Details are only returned when the event is inside the caller's scope."""
    out = {"client_uuid": str(existing.client_uuid), "duplicate": True}
    if p.scope.allows_station(existing.station_id):
        out.update(event_id=str(existing.id), status=existing.status, reject_reason=existing.reject_reason,
                   face_match_score=round(existing.face_match_score, 4), face_match_passed=existing.face_match_passed,
                   geo_fence_result=existing.geo_fence_result)
    return out

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import audit_service
from app.db import get_db
from app.deps import Principal, get_staff_in_scope, require, require_user, scoped_staff
from app.models import AuditAttendanceRequest, Notification, Staff

router = APIRouter(prefix="/api/audit-attendance", tags=["audit-attendance"])


def _req(r: AuditAttendanceRequest, staff: Staff | None = None) -> dict:
    return {"id": str(r.id), "staff_id": str(r.staff_id), "staff_name": staff.name if staff else None,
            "employee_code": staff.employee_code if staff else None, "station_id": str(r.station_id), "triggered_at": r.triggered_at,
            "notified_at": r.notified_at, "respond_by": r.respond_by, "responded_at": r.responded_at, "received_at": r.received_at,
            "response_status": r.response_status, "response_seconds": r.response_seconds, "responded_offline": r.responded_offline,
            "face_match_score": r.face_match_score, "alert_channel": r.alert_channel, "trigger_source": r.trigger_source, "note": r.note}


@router.get("")
def list_requests(station_id: uuid.UUID | None = None, status: str | None = None, limit: int = Query(100, le=500), offset: int = 0,
                  db: Session = Depends(get_db), p: Principal = Depends(require("audit_attendance.read"))):
    allowed = scoped_staff(db, p).with_entities(Staff.id)
    q = (db.query(AuditAttendanceRequest, Staff).join(Staff, Staff.id == AuditAttendanceRequest.staff_id)
         .filter(AuditAttendanceRequest.staff_id.in_(allowed.statement)))
    if station_id:
        p.scope.require_station(station_id)
        q = q.filter(AuditAttendanceRequest.station_id == station_id)
    if status:
        q = q.filter(AuditAttendanceRequest.response_status == status)
    total = q.count()
    rows = q.order_by(AuditAttendanceRequest.triggered_at.desc()).offset(offset).limit(limit).all()
    return {"total": total, "items": [_req(r, s) for r, s in rows]}


class TriggerIn(BaseModel):
    staff_id: uuid.UUID
    reason: str | None = Field(default=None, max_length=256)


@router.post("/trigger", status_code=201)
def trigger(body: TriggerIn, db: Session = Depends(get_db), p: Principal = Depends(require_user("audit_attendance.trigger"))):
    staff = get_staff_in_scope(db, p, body.staff_id)
    try:
        r = audit_service.trigger(db, staff, "manual", p.actor, body.reason)
    except audit_service.AuditError as e:
        db.rollback()
        raise HTTPException(e.status, str(e))
    db.commit()
    return _req(r, staff)


class RespondIn(BaseModel):
    client_uuid: uuid.UUID
    face_embedding: list[float]
    captured_at: datetime | None = None   # device capture time (required to honour offline responses)
    is_offline: bool = False


@router.post("/{audit_id}/respond")
def respond(audit_id: uuid.UUID, body: RespondIn, db: Session = Depends(get_db),
            p: Principal = Depends(require("audit_attendance.respond"))):
    """Respondent = a device at the station, or the audited staff member's own login. The result is decided
    server-side (face re-verified against the encrypted template; deadline judged by the server)."""
    req = db.get(AuditAttendanceRequest, audit_id)
    if not req or not p.scope.allows_station(req.station_id):
        raise HTTPException(404, "Invalid audit_id")
    staff = db.get(Staff, req.staff_id)
    if p.user is not None and staff.user_id != p.user.id:
        raise HTTPException(403, "You can only respond to your own audit request")
    if body.captured_at is not None and body.captured_at.tzinfo is None:
        raise HTTPException(422, "captured_at must include a timezone offset")
    try:
        r = audit_service.respond(db, audit_id, body.client_uuid, body.face_embedding, body.captured_at, p.actor, body.is_offline)
    except audit_service.AuditError as e:
        db.rollback()
        raise HTTPException(e.status, str(e))
    db.commit()
    return _req(r)


@router.post("/scheduler/tick")
def tick(db: Session = Depends(get_db), _: Principal = Depends(require_user("settings.manage"))):
    return audit_service.run_scheduler_tick(db)


@router.get("/notifications/pending")
def pending_notifications(db: Session = Depends(get_db), p: Principal = Depends(require("audit_attendance.read"))):
    """Outbox polled by kiosks (buzzer) / push workers. Phase 2 clients consume this contract."""
    q = db.query(Notification).filter(Notification.status == "queued")
    f = p.scope.station_filter(Notification.station_id)
    if f is not None:
        q = q.filter(f)
    return [{"id": str(n.id), "station_id": str(n.station_id), "staff_id": str(n.staff_id) if n.staff_id else None, "channel": n.channel,
             "kind": n.kind, "payload": n.payload, "created_at": n.created_at} for n in q.order_by(Notification.created_at).limit(200).all()]


@router.post("/notifications/{notification_id}/ack")
def ack_notification(notification_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require("audit_attendance.read"))):
    n = db.get(Notification, notification_id)
    if not n or not p.scope.allows_station(n.station_id):
        raise HTTPException(404, "Notification not found")
    n.status, n.delivered_at = "delivered", datetime.now(timezone.utc)
    db.commit()
    return {"status": n.status}

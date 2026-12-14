import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import settings_service
from app.db import get_db
from app.deps import Principal, require, scoped_staff
from app.models import AttendanceEvent, AuditAttendanceRequest, AuditLog, Staff, StaffDocument, User
from app.routers.attendance import event_dict

router = APIRouter(prefix="/api", tags=["dashboard"])


@router.get("/dashboard/summary")
def summary(station_id: uuid.UUID | None = None, db: Session = Depends(get_db), p: Principal = Depends(require("dashboard.read"))):
    if station_id:
        p.scope.require_station(station_id)
    staff_q = scoped_staff(db, p)
    if station_id:
        staff_q = staff_q.filter(Staff.station_id == station_id)
    ids = staff_q.with_entities(Staff.id).statement
    by_status = dict(staff_q.with_entities(Staff.status, func.count()).group_by(Staff.status).all())
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    att = db.query(AttendanceEvent).filter(AttendanceEvent.staff_id.in_(ids), AttendanceEvent.captured_at_utc >= since)
    present_today = (db.query(func.count(func.distinct(AttendanceEvent.staff_id))).filter(
        AttendanceEvent.staff_id.in_(ids), AttendanceEvent.captured_at_utc >= since, AttendanceEvent.status == "accepted",
        AttendanceEvent.punch_type == "in").scalar())
    aud = db.query(AuditAttendanceRequest.response_status, func.count()).filter(
        AuditAttendanceRequest.staff_id.in_(ids), AuditAttendanceRequest.triggered_at >= since).group_by(AuditAttendanceRequest.response_status).all()
    warn = int(settings_service.get(db, "doc_expiry_warn_days"))
    expiring = db.query(func.count()).select_from(StaffDocument).filter(
        StaffDocument.staff_id.in_(ids), StaffDocument.expiry_date.isnot(None),
        StaffDocument.expiry_date <= date.today() + timedelta(days=warn)).scalar()
    return {"staff_by_status": by_status, "total_staff": sum(by_status.values()), "present_last_24h": present_today,
            "punches_last_24h": att.filter(AttendanceEvent.status == "accepted").count(),
            "rejected_last_24h": att.filter(AttendanceEvent.status == "rejected").count(),
            "audits_last_24h": dict(aud), "pending_kyc": by_status.get("pending_kyc", 0), "documents_expiring_or_expired": expiring}


@router.get("/dashboard/live")
def live(station_id: uuid.UUID | None = None, limit: int = Query(30, le=200), db: Session = Depends(get_db),
         p: Principal = Depends(require("attendance.read"))):
    """Most recent punches (the dashboard polls this - near-real-time)."""
    ids = scoped_staff(db, p).with_entities(Staff.id).statement
    q = db.query(AttendanceEvent, Staff).join(Staff, Staff.id == AttendanceEvent.staff_id).filter(AttendanceEvent.staff_id.in_(ids))
    if station_id:
        p.scope.require_station(station_id)
        q = q.filter(AttendanceEvent.station_id == station_id)
    return [event_dict(e, s) for e, s in q.order_by(AttendanceEvent.received_at.desc()).limit(limit).all()]


@router.get("/audit-log")
def audit_log(action: str | None = None, station_id: uuid.UUID | None = None, target_id: str | None = None,
              date_from: date | None = None, date_to: date | None = None, limit: int = Query(100, le=500), offset: int = 0,
              db: Session = Depends(get_db), p: Principal = Depends(require("auditlog.read"))):
    q = db.query(AuditLog)
    f = p.scope.station_filter(AuditLog.station_id)
    if f is not None:  # non-global roles never see un-scoped / other-station entries
        q = q.filter(f)
    if station_id:
        p.scope.require_station(station_id)
        q = q.filter(AuditLog.station_id == station_id)
    if action:
        q = q.filter(AuditLog.action == action)
    if target_id:
        q = q.filter(AuditLog.target_id == target_id)
    if date_from:
        q = q.filter(AuditLog.timestamp >= datetime.combine(date_from, datetime.min.time(), tzinfo=timezone.utc))
    if date_to:
        q = q.filter(AuditLog.timestamp < datetime.combine(date_to + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc))
    total = q.count()
    users = {str(u.id): u.name for u in db.query(User).all()}
    rows = q.order_by(AuditLog.timestamp.desc()).offset(offset).limit(limit).all()
    return {"total": total, "items": [{"id": str(r.id), "timestamp": r.timestamp, "actor": users.get(r.actor_user_id, r.actor_user_id),
                                       "action": r.action, "target_type": r.target_type, "target_id": r.target_id,
                                       "station_id": str(r.station_id) if r.station_id else None, "reason": r.reason, "detail": r.detail}
                                      for r in rows]}

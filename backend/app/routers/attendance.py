import uuid
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import attendance_service as svc
from app import biometric, settings_service
from app.db import get_db
from app.deps import Principal, require, scoped_staff
from app.models import AttendanceEvent, Staff, Station

router = APIRouter(prefix="/api", tags=["attendance"])


class PunchIn(BaseModel):
    client_uuid: uuid.UUID
    staff_id: uuid.UUID
    station_id: uuid.UUID
    punch_type: str = Field(pattern="^(in|out)$")
    capture_method: str = Field(pattern="^(kiosk|mobile)$")
    captured_at: datetime
    face_embedding: list[float]
    client_face_match_score: float | None = None
    gps_lat: float | None = Field(default=None, ge=-90, le=90)
    gps_lon: float | None = Field(default=None, ge=-180, le=180)
    gps_accuracy_m: float | None = Field(default=None, ge=0)
    is_offline_captured: bool = False
    shift_id: uuid.UUID | None = None
    device_id: str | None = None


class SyncIn(BaseModel):
    events: list[PunchIn] = Field(max_length=500)


@router.post("/attendance")
def post_attendance(body: PunchIn, db: Session = Depends(get_db), p: Principal = Depends(require("attendance.ingest"))):
    try:
        return svc.ingest_event(db, p, body.model_dump())
    except svc.IngestError as e:
        db.rollback()
        raise HTTPException(e.status, str(e))


@router.post("/attendance/sync")
def sync_attendance(body: SyncIn, db: Session = Depends(get_db), p: Principal = Depends(require("attendance.ingest"))):
    """Batch upload of queued offline events. Safe to retry: results are per client_uuid and duplicates are
    reported as `duplicate: true`, never as errors. One invalid event never fails the others."""
    results = []
    for ev in body.events:
        try:
            r = svc.ingest_event(db, p, ev.model_dump())
        except svc.IngestError as e:
            db.rollback()
            r = {"client_uuid": str(ev.client_uuid), "status": "error", "error": str(e), "http_status": e.status}
        results.append(r)
    return {"results": results, "accepted": sum(1 for r in results if r.get("status") == "accepted" and not r.get("duplicate")),
            "rejected": sum(1 for r in results if r.get("status") == "rejected" and not r.get("duplicate")),
            "duplicates": sum(1 for r in results if r.get("duplicate")), "errors": sum(1 for r in results if r.get("status") == "error")}


class IdentifyIn(BaseModel):
    station_id: uuid.UUID
    face_embedding: list[float]


@router.post("/face/identify")
def identify(body: IdentifyIn, db: Session = Depends(get_db), p: Principal = Depends(require("face.match"))):
    """1:N lookup against the station's active roster, for kiosk UX. Returns a *candidate*; the punch itself is
    still verified 1:1 server-side on /attendance."""
    p.scope.require_station(body.station_id)
    st = db.get(Station, body.station_id)
    if not st:
        raise HTTPException(404, "Invalid station_id")
    dims = int(settings_service.get(db, "face_embedding_dims", st))
    try:
        sid, score = biometric.identify(db, st.id, body.face_embedding, dims, float(settings_service.get(db, "face_match_threshold", st)))
    except ValueError as e:
        raise HTTPException(422, str(e))
    staff = db.get(Staff, sid) if sid else None
    return {"matched": staff is not None, "score": round(score, 4),
            "staff": {"id": str(staff.id), "name": staff.name, "employee_code": staff.employee_code} if staff else None}


def event_dict(e: AttendanceEvent, staff: Staff | None = None) -> dict:
    return {"id": str(e.id), "client_uuid": str(e.client_uuid), "staff_id": str(e.staff_id), "staff_name": staff.name if staff else None,
            "employee_code": staff.employee_code if staff else None, "station_id": str(e.station_id), "device_id": e.device_id,
            "punch_type": e.punch_type, "capture_method": e.capture_method, "captured_at_local": e.captured_at_local,
            "captured_at_utc": e.captured_at_utc, "synced_at": e.synced_at, "gps_lat": e.gps_lat, "gps_lon": e.gps_lon,
            "geo_fence_result": e.geo_fence_result, "geo_distance_m": e.geo_distance_m, "face_match_score": e.face_match_score,
            "face_match_passed": e.face_match_passed, "is_offline_captured": e.is_offline_captured, "shift_id": str(e.shift_id) if e.shift_id else None,
            "status": e.status, "reject_reason": e.reject_reason}


@router.get("/attendance")
def list_attendance(station_id: uuid.UUID | None = None, staff_id: uuid.UUID | None = None, status: str | None = None,
                    date_from: date | None = None, date_to: date | None = None, limit: int = Query(100, le=1000), offset: int = 0,
                    db: Session = Depends(get_db), p: Principal = Depends(require("attendance.read"))):
    allowed = scoped_staff(db, p).with_entities(Staff.id)
    q = db.query(AttendanceEvent, Staff).join(Staff, Staff.id == AttendanceEvent.staff_id).filter(AttendanceEvent.staff_id.in_(allowed.statement))
    f = p.scope.station_filter(AttendanceEvent.station_id)
    if f is not None:
        q = q.filter(f)
    if station_id:
        p.scope.require_station(station_id)
        q = q.filter(AttendanceEvent.station_id == station_id)
    if staff_id:
        q = q.filter(AttendanceEvent.staff_id == staff_id)
    if status:
        q = q.filter(AttendanceEvent.status == status)
    if date_from:
        q = q.filter(AttendanceEvent.captured_at_local >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        q = q.filter(AttendanceEvent.captured_at_local < datetime.combine(date_to + timedelta(days=1), datetime.min.time()))
    total = q.count()
    rows = q.order_by(AttendanceEvent.captured_at_utc.desc()).offset(offset).limit(limit).all()
    return {"total": total, "items": [event_dict(e, s) for e, s in rows]}

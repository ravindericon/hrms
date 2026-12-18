"""Staff self-service for the user (mobile) app. Everything is resolved from the logged-in user's linked Staff
record - the client never chooses a staff_id or station_id, so a staff member can only act as themselves.

Face flow: the app runs detection + liveness on-device and uploads one JPEG; the server face engine turns it into an
embedding, enrols it, or verifies it 1:1 against the stored template. GPS is checked against the station geo-fence.
"""
import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import attendance_service as svc
from app import audit_service, biometric, face_engine, settings_service
from app.audit import write_log
from app.db import get_db
from app.deps import Principal, require_user
from app.models import AttendanceEvent, AuditAttendanceRequest, Notification, Shift, Staff, Station
from app.attendance_rules import OPEN_SHIFT_HOURS, staff_default_shift, work_days  # noqa: F401  (work_days re-exported)
from app.rbac import Scope

router = APIRouter(prefix="/api/me", tags=["self-service"])


def my_staff(db: Session, p: Principal) -> Staff:
    staff = db.query(Staff).filter(Staff.user_id == p.user.id).first()
    if not staff:
        raise HTTPException(404, "This login is not linked to a staff record")
    return staff


def _station(st: Station) -> dict:
    return {"id": str(st.id), "code": st.code, "name": st.name, "address": st.address, "timezone": st.timezone,
            "geo_fence": st.geo_fence}


def _event(e: AttendanceEvent, shift_name: str | None = None) -> dict:
    return {"id": str(e.id), "client_uuid": str(e.client_uuid), "punch_type": e.punch_type,
            "captured_at_local": e.captured_at_local, "captured_at_utc": e.captured_at_utc, "status": e.status,
            "reject_reason": e.reject_reason, "face_match_score": round(e.face_match_score, 3),
            "geo_fence_result": e.geo_fence_result, "geo_distance_m": round(e.geo_distance_m, 1) if e.geo_distance_m is not None else None,
            "is_offline_captured": e.is_offline_captured, "shift_name": shift_name,
            "regularized": (e.device_id or "").startswith("regularized:")}


def _manager(db: Session, s: Staff) -> dict | None:
    """Reporting manager as shown to the staff member (approves their leave)."""
    from app.models import Role, User
    m = db.get(User, s.manager_user_id) if s.manager_user_id else None
    if not m:
        return None
    role = db.get(Role, m.role)
    # if the manager is themselves a staff member with an app login, show their phone number too
    as_staff = db.query(Staff).filter(Staff.user_id == m.id).first()
    return {"id": str(m.id), "name": m.name, "email": m.email, "role": role.label if role else m.role,
            "phone": as_staff.contact_number if as_staff else None}


@router.get("")
def me(db: Session = Depends(get_db), p: Principal = Depends(require_user("self.attendance"))):
    s = my_staff(db, p)
    st = db.get(Station, s.station_id)
    last = (db.query(AttendanceEvent).filter(AttendanceEvent.staff_id == s.id, AttendanceEvent.status == "accepted")
            .order_by(AttendanceEvent.captured_at_utc.desc()).first())
    now = datetime.now(timezone.utc)
    on_duty = (last is not None and last.punch_type == "in"
               and last.captured_at_utc >= now - timedelta(hours=OPEN_SHIFT_HOURS))
    today_local = now.astimezone(svc.station_tz(st)).date()
    recent = (db.query(AttendanceEvent)
              .filter(AttendanceEvent.staff_id == s.id, AttendanceEvent.status == "accepted",
                      AttendanceEvent.captured_at_utc >= now - timedelta(hours=24 + OPEN_SHIFT_HOURS))
              .order_by(AttendanceEvent.captured_at_utc).all())
    today = next((d for d in work_days(recent, now) if d["date"] == today_local.isoformat()), None)
    if today is None and on_duty:  # still on a shift that started yesterday: show that one
        today = work_days(recent, now)[0]
    return {"staff": {"id": str(s.id), "employee_code": s.employee_code, "name": s.name, "contact_number": s.contact_number,
                      "status": s.status, "has_face_template": s.has_face_template},
            "manager": _manager(db, s),
            "station": _station(st),
            "rules": {"geo_max_accuracy_m": settings_service.get(db, "geo_max_accuracy_m", st),
                      "face_model": face_engine.MODEL_NAME},
            "last_accepted_punch": _event(last) if last else None,
            # same rule the server applies to /punch: on duty -> only OUT allowed, otherwise only IN
            "on_duty": on_duty, "next_punch": "out" if on_duty else "in",
            # worked_seconds = finished IN->OUT pairs; while on duty the app adds (now - open_since) live
            "today": today, "server_time": now,
            "shift": staff_default_shift(db, s).as_dict(),
            # approved outdoor duty today: punches are allowed away from the branch (GPS still recorded)
            "outdoor_duty_today": svc.on_outdoor_duty(db, s.id, today_local)}


class FaceIn(BaseModel):
    image_base64: str = Field(min_length=100)
    liveness: dict = {}          # on-device liveness evidence (e.g. {"blink": true, "head_turn": true}); recorded only


@router.put("/face")
def enrol_my_face(body: FaceIn, db: Session = Depends(get_db), p: Principal = Depends(require_user("self.attendance"))):
    """Self-enrolment, allowed once. Re-enrolment needs a supervisor (delete the template from the dashboard first)."""
    s = my_staff(db, p)
    if s.status in ("blacklisted", "inactive"):
        raise HTTPException(409, f"Cannot enrol: staff is {s.status}")
    if s.has_face_template:
        raise HTTPException(409, "Face already enrolled. Ask your supervisor to reset it.")
    try:
        emb, info = face_engine.embed(body.image_base64)
    except face_engine.FaceImageError as e:
        raise HTTPException(422, str(e))
    t = biometric.enroll(db, s, emb, face_engine.EMBEDDING_DIMS)
    db.flush()  # assigns the default version so the audit entry records it
    write_log(db, p.actor, "face_template_enroll", "FaceTemplate", s.id, s.station_id,
              detail={"version": t.version, "via": "mobile_self", "liveness": body.liveness, **info})
    db.commit()
    return {"enrolled": True, "status": s.status, "det_score": info["det_score"]}


class MyPunchIn(BaseModel):
    client_uuid: uuid.UUID
    punch_type: str = Field(pattern="^(in|out)$")
    captured_at: datetime
    image_base64: str = Field(min_length=100)
    gps_lat: float | None = Field(default=None, ge=-90, le=90)
    gps_lon: float | None = Field(default=None, ge=-180, le=180)
    gps_accuracy_m: float | None = Field(default=None, ge=0)
    is_mock_location: bool = False
    is_offline_captured: bool = False
    liveness: dict = {}


def check_punch_sequence(db: Session, s: Staff, punch_type: str, captured_at: datetime) -> None:
    """IN and OUT must alternate. Judged against the last ACCEPTED punch captured before this one (offline punches
    arriving late are placed by their capture time). Violations are refused with 409, not stored as attendance."""
    cap = captured_at.astimezone(timezone.utc)
    last = (db.query(AttendanceEvent)
            .filter(AttendanceEvent.staff_id == s.id, AttendanceEvent.status == "accepted",
                    AttendanceEvent.captured_at_utc < cap,
                    AttendanceEvent.captured_at_utc >= cap - timedelta(hours=OPEN_SHIFT_HOURS))
            .order_by(AttendanceEvent.captured_at_utc.desc()).first())
    on_duty = last is not None and last.punch_type == "in"
    when = last.captured_at_local.strftime("%d %b %I:%M %p") if last else ""
    if punch_type == "in" and on_duty:
        raise HTTPException(409, f"You already punched IN at {when}. Punch OUT first.")
    if punch_type == "out" and not on_duty:
        raise HTTPException(409, f"You punched OUT at {when}. Punch IN first." if last else "You have not punched IN yet.")


@router.post("/punch")
def my_punch(body: MyPunchIn, db: Session = Depends(get_db), p: Principal = Depends(require_user("self.attendance"))):
    """Idempotent on client_uuid. Returns the same shape as POST /api/attendance (accepted | rejected + reason)."""
    s = my_staff(db, p)
    # act with a principal limited to the staff member's own station
    me_p = Principal(scope=Scope(station_ids={s.station_id}), caps={"attendance.ingest"}, user=p.user)
    existing = db.query(AttendanceEvent).filter(AttendanceEvent.client_uuid == body.client_uuid).first()
    if existing is not None:
        return svc._dup(me_p, existing)
    if body.captured_at.tzinfo is None:
        raise HTTPException(422, "captured_at must include a timezone offset")
    check_punch_sequence(db, s, body.punch_type, body.captured_at)
    try:
        emb, info = face_engine.embed(body.image_base64)
    except face_engine.FaceImageError as e:
        raise HTTPException(422, str(e))
    payload = {"client_uuid": body.client_uuid, "staff_id": s.id, "station_id": s.station_id, "punch_type": body.punch_type,
               "capture_method": "mobile", "captured_at": body.captured_at, "face_embedding": emb,
               "gps_lat": body.gps_lat, "gps_lon": body.gps_lon, "gps_accuracy_m": body.gps_accuracy_m,
               "is_offline_captured": body.is_offline_captured, "device_id": f"user:{p.user.id}",
               "face_dims": face_engine.EMBEDDING_DIMS,
               "face_threshold": settings_service.get(db, "face_engine_match_threshold", db.get(Station, s.station_id)),
               "forced_reject": "mock_location" if body.is_mock_location else None}
    try:
        return svc.ingest_event(db, me_p, payload)
    except svc.IngestError as e:
        db.rollback()
        raise HTTPException(e.status, str(e))


@router.get("/attendance")
def my_attendance(days: int = Query(30, ge=1, le=366), limit: int = Query(200, le=1000),
                  db: Session = Depends(get_db), p: Principal = Depends(require_user("self.attendance"))):
    s = my_staff(db, p)
    st = db.get(Station, s.station_id)
    now = datetime.now(timezone.utc)
    today_local = now.astimezone(svc.station_tz(st)).date()
    since = datetime.combine(today_local - timedelta(days=days - 1), datetime.min.time())
    rows = (db.query(AttendanceEvent, Shift.name).outerjoin(Shift, Shift.id == AttendanceEvent.shift_id)
            .filter(AttendanceEvent.staff_id == s.id, AttendanceEvent.captured_at_local >= since)
            .order_by(AttendanceEvent.captured_at_utc.desc()).limit(limit).all())
    events = [e for e, _ in rows]
    day_list = work_days(list(reversed(events)), now)
    return {"items": [_event(e, n) for e, n in rows], "days": day_list,
            "total_worked_seconds": sum(d["worked_seconds"] for d in day_list), "server_time": now}


# ---------------------------------------------------------------- spot checks (audit attendance)
def _audit(r: AuditAttendanceRequest) -> dict:
    now = datetime.now(timezone.utc)
    return {"id": str(r.id), "triggered_at": r.triggered_at, "respond_by": r.respond_by,
            "seconds_left": max(0, int((r.respond_by - now).total_seconds())) if r.response_status == "pending" else 0,
            "status": r.response_status, "source": r.trigger_source, "note": r.note,
            "responded_at": r.responded_at, "face_match_score": round(r.face_match_score, 3) if r.face_match_score is not None else None}


@router.get("/audits")
def my_audits(db: Session = Depends(get_db), p: Principal = Depends(require_user("self.attendance"))):
    """Polled by the user app (until push is wired): open spot checks + the last few results.
    Fetching counts as delivery of the queued push notifications for this staff member."""
    s = my_staff(db, p)
    pending = (db.query(AuditAttendanceRequest).filter(AuditAttendanceRequest.staff_id == s.id,
                                                      AuditAttendanceRequest.response_status == "pending")
               .order_by(AuditAttendanceRequest.triggered_at).all())
    recent = (db.query(AuditAttendanceRequest).filter(AuditAttendanceRequest.staff_id == s.id,
                                                     AuditAttendanceRequest.response_status != "pending")
              .order_by(AuditAttendanceRequest.triggered_at.desc()).limit(10).all())
    if pending:
        now = datetime.now(timezone.utc)
        (db.query(Notification).filter(Notification.staff_id == s.id, Notification.channel == "push",
                                       Notification.status == "queued")
         .update({"status": "delivered", "delivered_at": now}, synchronize_session=False))
        db.commit()
    return {"pending": [_audit(r) for r in pending], "recent": [_audit(r) for r in recent]}


class AuditRespondIn(BaseModel):
    client_uuid: uuid.UUID
    image_base64: str = Field(min_length=100)
    captured_at: datetime
    is_offline: bool = False
    liveness: dict = {}


@router.post("/audits/{audit_id}/respond")
def respond_my_audit(audit_id: uuid.UUID, body: AuditRespondIn, db: Session = Depends(get_db),
                     p: Principal = Depends(require_user("self.attendance"))):
    """Face photo -> server embedding -> 1:1 verify. Deadline judged by the server (offline grace applies).
    Idempotent on client_uuid."""
    s = my_staff(db, p)
    req = db.get(AuditAttendanceRequest, audit_id)
    if not req or req.staff_id != s.id:
        raise HTTPException(404, "Invalid audit_id")
    if body.captured_at.tzinfo is None:
        raise HTTPException(422, "captured_at must include a timezone offset")
    if req.response_client_uuid == body.client_uuid:
        return _audit(req)
    try:
        emb, info = face_engine.embed(body.image_base64)
    except face_engine.FaceImageError as e:
        raise HTTPException(422, str(e))
    st = db.get(Station, s.station_id)
    try:
        r = audit_service.respond(db, audit_id, body.client_uuid, emb, body.captured_at, p.actor, body.is_offline,
                                  dims=face_engine.EMBEDDING_DIMS,
                                  threshold=float(settings_service.get(db, "face_engine_match_threshold", st)),
                                  detail={"via": "user_app", "liveness": body.liveness})
    except audit_service.AuditError as e:
        db.rollback()
        raise HTTPException(e.status, str(e))
    db.commit()
    return _audit(r)


# ---------------------------------------------------------------- my leave
@router.get("/leave")
def my_leave(db: Session = Depends(get_db), p: Principal = Depends(require_user("self.attendance"))):
    from app import leave_service as ls
    from app.models import LeaveRequest
    s = my_staff(db, p)
    rows = (db.query(LeaveRequest).filter(LeaveRequest.staff_id == s.id)
            .order_by(LeaveRequest.created_at.desc()).limit(100).all())
    return {"balances": ls.balances(db, s), "requests": [ls.leave_dict(db, l, s) for l in rows],
            "manager": _manager(db, s)}


class MyLeaveIn(BaseModel):
    leave_type: str = Field(min_length=2, max_length=32)
    start_date: date
    end_date: date
    reason: str | None = Field(default=None, max_length=256)


@router.post("/leave", status_code=201)
def apply_my_leave(body: MyLeaveIn, db: Session = Depends(get_db), p: Principal = Depends(require_user("self.attendance"))):
    from app import leave_service as ls
    s = my_staff(db, p)
    l = ls.apply(db, s, p.actor, body.leave_type, body.start_date, body.end_date, body.reason, "app")
    db.commit()
    return ls.leave_dict(db, l, s)


@router.post("/leave/{leave_id}/cancel")
def cancel_my_leave(leave_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_user("self.attendance"))):
    from app import leave_service as ls
    from app.models import LeaveRequest
    s = my_staff(db, p)
    l = db.get(LeaveRequest, leave_id)
    if not l or l.staff_id != s.id:
        raise HTTPException(404, "Leave not found")
    ls.cancel(db, p.actor, l)
    db.commit()
    return ls.leave_dict(db, l, s)


# ---------------------------------------------------------------- my holidays
@router.get("/holidays")
def my_holidays(year: int | None = Query(None, ge=2000, le=2100), db: Session = Depends(get_db),
                p: Principal = Depends(require_user("self.attendance"))):
    """Holidays for my station's region. Default: the rest of this year + all of next year (for the calendar and the
    leave form)."""
    from app import holiday_service as hs
    s = my_staff(db, p)
    if year:
        a, b = date(year, 1, 1), date(year, 12, 31)
    else:
        a, b = date(date.today().year, 1, 1), date(date.today().year + 1, 12, 31)
    return [hs.holiday_dict(db, h) for h in hs.for_staff(db, s, a, b)]


# ---------------------------------------------------------------- my regularization requests
@router.get("/regularizations")
def my_regularizations(db: Session = Depends(get_db), p: Principal = Depends(require_user("self.attendance"))):
    from app import regularization_service as rs
    from app.models import RegularizationRequest
    s = my_staff(db, p)
    rows = (db.query(RegularizationRequest).filter(RegularizationRequest.staff_id == s.id)
            .order_by(RegularizationRequest.created_at.desc()).limit(100).all())
    return {"requests": [rs.reg_dict(db, r, s) for r in rows], "kinds": rs.KINDS, "max_back_days": rs.MAX_BACK_DAYS,
            "manager": _manager(db, s)}


class MyRegIn(BaseModel):
    date: date
    kind: str = Field(pattern="^(missed_in|missed_out|full_day)$")
    in_time: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    out_time: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    reason: str = Field(min_length=1, max_length=256)


@router.post("/regularizations", status_code=201)
def apply_my_regularization(body: MyRegIn, db: Session = Depends(get_db),
                            p: Principal = Depends(require_user("self.attendance"))):
    from app import regularization_service as rs
    s = my_staff(db, p)
    r = rs.apply(db, s, p.actor, body.date, body.kind, body.in_time, body.out_time, body.reason, "app")
    db.commit()
    return rs.reg_dict(db, r, s)


@router.post("/regularizations/{req_id}/cancel")
def cancel_my_regularization(req_id: uuid.UUID, db: Session = Depends(get_db),
                             p: Principal = Depends(require_user("self.attendance"))):
    from app import regularization_service as rs
    from app.models import RegularizationRequest
    s = my_staff(db, p)
    r = db.get(RegularizationRequest, req_id)
    if not r or r.staff_id != s.id:
        raise HTTPException(404, "Request not found")
    rs.cancel(db, p.actor, r)
    db.commit()
    return rs.reg_dict(db, r, s)


# ---------------------------------------------------------------- my attendance calendar
@router.get("/calendar")
def my_calendar(month: str | None = Query(None, pattern=r"^\d{4}-\d{2}$"), db: Session = Depends(get_db),
                p: Principal = Depends(require_user("self.attendance"))):
    """Month view: status per day (present / half day / absent / leave / holiday / weekly off ...), punches, totals."""
    from app.attendance_rules import month_calendar
    s = my_staff(db, p)
    if month:
        y, m = map(int, month.split("-"))
    else:
        t = date.today()
        y, m = t.year, t.month
    return month_calendar(db, s, y, m)


# ---------------------------------------------------------------- my documents
@router.get("/documents")
def my_documents(db: Session = Depends(get_db), p: Principal = Depends(require_user("self.attendance"))):
    from app import document_service as ds
    from app.models import StaffDocument
    s = my_staff(db, p)
    rows = (db.query(StaffDocument).filter(StaffDocument.staff_id == s.id)
            .order_by(StaffDocument.created_at.desc()).all())
    return {"documents": [ds.doc_dict(d) for d in rows], "types": ds.types_catalogue()}


@router.post("/documents", status_code=201)
async def upload_my_document(doc_type: str = Form(...), doc_number: str | None = Form(None),
                             details: str | None = Form(None), file: UploadFile | None = File(None),
                             db: Session = Depends(get_db), p: Principal = Depends(require_user("self.attendance"))):
    from app import document_service as ds
    s = my_staff(db, p)
    d = await ds.create(db, s, p.actor, "app", doc_type, doc_number, details, file)
    db.commit()
    return ds.doc_dict(d)


@router.delete("/documents/{doc_id}")
def delete_my_document(doc_id: uuid.UUID, db: Session = Depends(get_db),
                       p: Principal = Depends(require_user("self.attendance"))):
    from app import document_service as ds
    from app.models import StaffDocument
    s = my_staff(db, p)
    d = db.get(StaffDocument, doc_id)
    if not d or d.staff_id != s.id:
        raise HTTPException(404, "Document not found")
    ds.delete(db, p.actor, d)
    db.commit()
    return {"deleted": True}


# ---------------------------------------------------------------- my payslips
@router.get("/payslips")
def my_payslips(db: Session = Depends(get_db), p: Principal = Depends(require_user("self.attendance"))):
    """My payslips (newest first). `to_verify` = generated, not yet confirmed, salary not credited yet."""
    from app import payroll_service as ps
    from app.models import PayrollRun, Payslip, SalaryStructure
    s = my_staff(db, p)
    rows = (db.query(Payslip, PayrollRun).join(PayrollRun, PayrollRun.id == Payslip.run_id)
            .filter(Payslip.staff_id == s.id).order_by(Payslip.period.desc()).limit(36).all())
    slips = [ps.slip_dict(db, x, s, r) for x, r in rows]
    ss = db.get(SalaryStructure, s.id)
    return {"payslips": slips, "to_verify": [x for x in slips if x["status"] == "generated"],
            "salary": {"monthly_gross": ss.monthly_gross, "annual_ctc": ss.monthly_gross * 12,
                       "bank": {"bank_name": ss.bank_name, "account": ps.mask_account(ss.account_number), "ifsc": ss.ifsc}}
            if ss else None}


def _my_slip(db: Session, p: Principal, slip_id: uuid.UUID):
    from app.models import Payslip
    s = my_staff(db, p)
    slip = db.get(Payslip, slip_id)
    if not slip or slip.staff_id != s.id:
        raise HTTPException(404, "Payslip not found")
    return s, slip


@router.post("/payslips/{slip_id}/verify")
def verify_my_payslip(slip_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_user("self.attendance"))):
    from app import payroll_service as ps
    s, slip = _my_slip(db, p, slip_id)
    if slip.status != "generated":
        raise HTTPException(409, f"This payslip is already {slip.status}")
    slip.status, slip.employee_verified_at = "verified", datetime.now(timezone.utc)
    write_log(db, p.actor, "payslip_verified", "Payslip", slip.id, s.station_id)
    db.commit()
    return ps.slip_dict(db, slip, s)


class QueryIn(BaseModel):
    text: str = Field(min_length=5, max_length=512)


@router.post("/payslips/{slip_id}/query")
def query_my_payslip(slip_id: uuid.UUID, body: QueryIn, db: Session = Depends(get_db),
                     p: Principal = Depends(require_user("self.attendance"))):
    """Something looks wrong: puts the payslip on hold for HR to answer before the credit."""
    from app import payroll_service as ps
    s, slip = _my_slip(db, p, slip_id)
    if slip.status == "paid":
        raise HTTPException(409, "Salary already credited - contact HR")
    slip.status, slip.query_text, slip.query_reply = "query", body.text.strip(), None
    write_log(db, p.actor, "payslip_query", "Payslip", slip.id, s.station_id, body.text)
    db.commit()
    return ps.slip_dict(db, slip, s)


# ---------------------------------------------------------------- account deletion (Play Store requirement)
class DeletionIn(BaseModel):
    reason: str | None = Field(default=None, max_length=300)


@router.post("/deletion-request")
def request_deletion(body: DeletionIn, db: Session = Depends(get_db), p: Principal = Depends(require_user("self.attendance"))):
    """Ask HR to delete my account and personal data. HR completes it (and keeps only records the law requires)."""
    from app import automation_service
    s = my_staff(db, p)
    automation_service.request_account_deletion(db, s, "app", body.reason)
    write_log(db, p.actor, "account_deletion_request", "Staff", s.id, s.station_id, body.reason)
    db.commit()
    return {"requested": True,
            "message": "Your request has been sent to HR. Your account and personal data will be deleted within 30 days, "
                       "except records the law requires us to keep (attendance, payroll), which are deleted when that "
                       "period ends."}

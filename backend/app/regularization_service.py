"""Attendance regularization: a staff member asks to fix a day where they forgot to punch.

kinds:
  missed_out - punched IN, forgot OUT  -> adds an OUT at `out_time` (must be after that day's open IN)
  missed_in  - forgot IN, punched OUT  -> adds an IN at `in_time` (must be before that day's first OUT)
  full_day   - forgot both             -> adds IN + OUT (the day must have no punches)

Routing and approval rights are the same as leave (reporting manager; head-office admins may step in; staff without
a manager -> station approvers). On approval the fix is re-validated, then the punches are written as ACCEPTED events
with capture_method 'manual' and device_id 'regularized:<request id>' (visible as such everywhere).
"""
import uuid
from datetime import date, datetime, time, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app import leave_service
from app.attendance_service import resolve_shift, station_tz
from app.audit import write_log
from app.deps import Principal
from app.models import AttendanceEvent, RegularizationRequest, Staff, Station, User

MAX_BACK_DAYS = 30
KINDS = {"missed_in": "Forgot to punch IN", "missed_out": "Forgot to punch OUT", "full_day": "Forgot both IN and OUT"}


def _hhmm(v: str | None, label: str) -> time | None:
    if v is None:
        return None
    try:
        h, m = v.split(":")
        return time(int(h), int(m))
    except (ValueError, TypeError):
        raise HTTPException(422, f"{label} must be HH:MM")


def _day_events(db: Session, staff: Staff, d: date) -> list[AttendanceEvent]:
    start = datetime.combine(d, time.min)
    return (db.query(AttendanceEvent)
            .filter(AttendanceEvent.staff_id == staff.id, AttendanceEvent.status == "accepted",
                    AttendanceEvent.captured_at_local >= start, AttendanceEvent.captured_at_local < start + timedelta(days=1))
            .order_by(AttendanceEvent.captured_at_utc).all())


def _check(db: Session, staff: Staff, d: date, kind: str, tin: time | None, tout: time | None) -> None:
    """Raises 409/422 when the fix doesn't fit the day's actual punches."""
    st = db.get(Station, staff.station_id)
    now_local = datetime.now(timezone.utc).astimezone(station_tz(st)).replace(tzinfo=None)
    for t, label in ((tin, "IN"), (tout, "OUT")):
        if t and datetime.combine(d, t) > now_local:
            raise HTTPException(422, f"{label} time is in the future")
    ev = _day_events(db, staff, d)
    if kind == "full_day":
        if ev:
            raise HTTPException(409, "You already have punches on this day - choose 'forgot IN' or 'forgot OUT'")
        if tin >= tout:
            raise HTTPException(422, "OUT time must be after IN time")
    elif kind == "missed_out":
        if not ev or ev[-1].punch_type != "in":
            raise HTTPException(409, "There is no open punch IN on this day to close")
        if datetime.combine(d, tout) <= ev[-1].captured_at_local:
            raise HTTPException(422, f"OUT time must be after your IN at {ev[-1].captured_at_local:%H:%M}")
    elif kind == "missed_in":
        if not ev or ev[0].punch_type != "out":
            raise HTTPException(409, "This day does not start with a punch OUT - nothing to fix")
        if datetime.combine(d, tin) >= ev[0].captured_at_local:
            raise HTTPException(422, f"IN time must be before your OUT at {ev[0].captured_at_local:%H:%M}")


def apply(db: Session, staff: Staff, actor: str, d: date, kind: str, in_time: str | None, out_time: str | None,
          reason: str, via: str) -> RegularizationRequest:
    if kind not in KINDS:
        raise HTTPException(422, "Unknown regularization type")
    st = db.get(Station, staff.station_id)
    today = datetime.now(timezone.utc).astimezone(station_tz(st)).date()
    if d > today:
        raise HTTPException(422, "You can only regularize past days or today")
    if d < today - timedelta(days=MAX_BACK_DAYS):
        raise HTTPException(422, f"Only the last {MAX_BACK_DAYS} days can be regularized")
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise HTTPException(422, "Please give a reason (at least 5 characters)")
    tin, tout = _hhmm(in_time, "IN time"), _hhmm(out_time, "OUT time")
    if kind in ("missed_in", "full_day") and tin is None:
        raise HTTPException(422, "IN time is required")
    if kind in ("missed_out", "full_day") and tout is None:
        raise HTTPException(422, "OUT time is required")
    if kind == "missed_in":
        tout, out_time = None, None
    if kind == "missed_out":
        tin, in_time = None, None
    if db.query(RegularizationRequest).filter(RegularizationRequest.staff_id == staff.id, RegularizationRequest.date == d,
                                              RegularizationRequest.status == "pending").first():
        raise HTTPException(409, "You already have a pending request for this day")
    _check(db, staff, d, kind, tin, tout)
    r = RegularizationRequest(staff_id=staff.id, station_id=staff.station_id, date=d, kind=kind, in_time=in_time,
                              out_time=out_time, reason=reason, approver_user_id=staff.manager_user_id, applied_via=via)
    db.add(r)
    db.flush()
    write_log(db, actor, "regularization_apply", "RegularizationRequest", r.id, staff.station_id, kind,
              {"staff_id": str(staff.id), "date": str(d), "in": in_time, "out": out_time})
    return r


def _add_punch(db: Session, staff: Staff, st: Station, r: RegularizationRequest, ptype: str, t: time) -> AttendanceEvent:
    local = datetime.combine(r.date, t)
    utc = local.replace(tzinfo=station_tz(st)).astimezone(timezone.utc)
    now = datetime.now(timezone.utc)
    e = AttendanceEvent(client_uuid=uuid.uuid4(), staff_id=staff.id, station_id=st.id, device_id=f"regularized:{r.id}",
                        punch_type=ptype, capture_method="manual", captured_at_local=local, captured_at_utc=utc,
                        received_at=now, synced_at=None, face_match_score=0.0, face_match_passed=False,
                        is_offline_captured=False, shift_id=resolve_shift(db, staff, st, local, None), status="accepted")
    db.add(e)
    return e


def decide(db: Session, p: Principal, r: RegularizationRequest, status: str, note: str | None) -> RegularizationRequest:
    staff = db.get(Staff, r.staff_id)
    if not leave_service.can_decide(db, p, r, staff):
        own = p.user is not None and staff.user_id == p.user.id
        raise HTTPException(403 if own else 404, "You cannot approve your own request" if own else "Request not found")
    if r.status != "pending":
        raise HTTPException(409, f"Already {r.status}")
    note = (note or "").strip() or None
    if status == "rejected" and not note:
        raise HTTPException(422, "A reason is required to reject")
    if status == "approved":
        tin, tout = _hhmm(r.in_time, "IN time"), _hhmm(r.out_time, "OUT time")
        _check(db, staff, r.date, r.kind, tin, tout)  # the day may have changed since the request
        st = db.get(Station, staff.station_id)
        if tin:
            _add_punch(db, staff, st, r, "in", tin)
        if tout:
            _add_punch(db, staff, st, r, "out", tout)
    r.status, r.decided_by, r.decided_at, r.decision_note = status, p.user.id if p.user else None, datetime.now(timezone.utc), note
    write_log(db, p.actor, f"regularization_{status}", "RegularizationRequest", r.id, r.station_id, note,
              {"staff_id": str(staff.id), "date": str(r.date), "kind": r.kind})
    return r


def cancel(db: Session, actor: str, r: RegularizationRequest) -> RegularizationRequest:
    if r.status != "pending":
        raise HTTPException(409, "Only pending requests can be cancelled")
    r.status, r.decided_at = "cancelled", datetime.now(timezone.utc)
    write_log(db, actor, "regularization_cancel", "RegularizationRequest", r.id, r.station_id)
    return r


def reg_dict(db: Session, r: RegularizationRequest, s: Staff | None = None) -> dict:
    s = s or db.get(Staff, r.staff_id)
    name = lambda uid: (db.get(User, uid).name if uid and db.get(User, uid) else None)  # noqa: E731
    return {"id": str(r.id), "staff_id": str(r.staff_id), "staff_name": s.name if s else None,
            "employee_code": s.employee_code if s else None, "station_id": str(r.station_id), "date": r.date,
            "kind": r.kind, "kind_label": KINDS.get(r.kind, r.kind), "in_time": r.in_time, "out_time": r.out_time,
            "reason": r.reason, "status": r.status, "applied_via": r.applied_via, "created_at": r.created_at,
            "approver_user_id": str(r.approver_user_id) if r.approver_user_id else None,
            "approver_name": name(r.approver_user_id), "decided_by_name": name(r.decided_by),
            "decided_at": r.decided_at, "decision_note": r.decision_note}

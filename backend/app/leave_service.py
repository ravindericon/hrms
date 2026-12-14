"""Leave rules shared by the dashboard (/api/leave), the staff app (/api/me/leave) and managers (/api/team).

* Leave types are configurable (LeaveType). Types with an `annual_quota` have a yearly balance:
  remaining = quota - approved days - pending days (pending is held so a staff member can't over-apply).
* Each staff member may have a reporting manager (Staff.manager_user_id). A new request is routed to that manager
  (`approver_user_id`, frozen at apply time). The manager decides in the app or the dashboard. Only head-office
  admins (global scope + `leave.approve`) may step in for an absent manager. Staff WITHOUT a manager fall back to
  any `leave.approve` holder over their station.
* Nobody decides their own leave.
"""
import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app import holiday_service
from app.audit import write_log
from app.deps import Principal, scoped_staff
from app.models import LeaveRequest, LeaveType, Staff, User

MAX_BACKDATE_DAYS = 30
OPEN_STATUSES = ("pending", "approved")


def leave_days(start: date, end: date) -> float:
    return float((end - start).days + 1)


def active_types(db: Session) -> list[LeaveType]:
    return db.query(LeaveType).filter(LeaveType.active.is_(True)).order_by(LeaveType.sort_order, LeaveType.name).all()


def type_dict(t: LeaveType) -> dict:
    return {"code": t.code, "name": t.name, "annual_quota": t.annual_quota, "requires_reason": t.requires_reason,
            "description": t.description, "sort_order": t.sort_order, "active": t.active}


def _days_in_year(db: Session, staff: Staff, lv: LeaveRequest, year: int) -> float:
    """Leave days of `lv` falling in `year`, holidays excluded."""
    a, b = max(lv.start_date, date(year, 1, 1)), min(lv.end_date, date(year, 12, 31))
    if b < a:
        return 0.0
    if lv.days is not None and lv.start_date.year == lv.end_date.year == year:
        return float(lv.days)  # frozen at apply time
    return holiday_service.working_days(db, staff, a, b)


def balances(db: Session, staff: Staff, year: int | None = None) -> list[dict]:
    year = year or date.today().year
    rows = (db.query(LeaveRequest).filter(LeaveRequest.staff_id == staff.id, LeaveRequest.status.in_(OPEN_STATUSES),
                                          LeaveRequest.start_date <= date(year, 12, 31), LeaveRequest.end_date >= date(year, 1, 1))
            .all())
    out = []
    for t in active_types(db):
        used = sum(_days_in_year(db, staff, l, year) for l in rows if l.leave_type == t.code and l.status == "approved")
        pending = sum(_days_in_year(db, staff, l, year) for l in rows if l.leave_type == t.code and l.status == "pending")
        out.append({**type_dict(t), "year": year, "used": used, "pending": pending,
                    "remaining": None if t.annual_quota is None else max(0.0, t.annual_quota - used - pending)})
    return out


def _name(db: Session, user_id) -> str | None:
    u = db.get(User, user_id) if user_id else None
    return u.name if u else None


def leave_dict(db: Session, l: LeaveRequest, s: Staff | None = None) -> dict:
    s = s or db.get(Staff, l.staff_id)
    t = db.get(LeaveType, l.leave_type)
    return {"id": str(l.id), "staff_id": str(l.staff_id), "staff_name": s.name if s else None,
            "employee_code": s.employee_code if s else None, "station_id": str(l.station_id),
            "leave_type": l.leave_type, "leave_type_name": t.name if t else l.leave_type,
            "start_date": l.start_date, "end_date": l.end_date,
            "days": l.days if l.days is not None else leave_days(l.start_date, l.end_date),
            "holidays_in_range": [{"date": h.date, "name": h.name} for h in holiday_service.for_staff(db, s, l.start_date, l.end_date)] if s else [],
            "reason": l.reason, "status": l.status, "reconciled": l.reconciled, "applied_via": l.applied_via,
            "created_at": l.created_at, "approver_user_id": str(l.approver_user_id) if l.approver_user_id else None,
            "approver_name": _name(db, l.approver_user_id), "decided_by_name": _name(db, l.decided_by),
            "decided_at": l.decided_at, "decision_note": l.decision_note}


def apply(db: Session, staff: Staff, actor: str, leave_type: str, start: date, end: date, reason: str | None,
          via: str) -> LeaveRequest:
    t = db.get(LeaveType, leave_type)
    if not t or not t.active:
        raise HTTPException(422, "Unknown leave type")
    if end < start:
        raise HTTPException(422, "End date is before start date")
    if via == "app" and start < date.today() - timedelta(days=MAX_BACKDATE_DAYS):  # supervisors may record older leave
        raise HTTPException(422, f"Leave can be back-dated by at most {MAX_BACKDATE_DAYS} days")
    reason = (reason or "").strip() or None
    if t.requires_reason and not reason:
        raise HTTPException(422, f"A reason is required for {t.name}")
    overlap = (db.query(LeaveRequest).filter(LeaveRequest.staff_id == staff.id, LeaveRequest.status.in_(OPEN_STATUSES),
                                             LeaveRequest.start_date <= end, LeaveRequest.end_date >= start).first())
    if overlap:
        raise HTTPException(409, f"Overlaps your {overlap.status} leave {overlap.start_date:%d %b} - {overlap.end_date:%d %b}")
    days = holiday_service.working_days(db, staff, start, end)
    if days <= 0:
        raise HTTPException(422, "The selected dates are all holidays - no leave needed")
    if t.annual_quota is not None:
        for year in range(start.year, end.year + 1):
            bal = next(b for b in balances(db, staff, year) if b["code"] == t.code)
            need = _days_in_year(db, staff, LeaveRequest(start_date=start, end_date=end), year)
            if need > bal["remaining"]:
                raise HTTPException(409, f"Not enough {t.name} balance for {year}: {bal['remaining']:g} day(s) left, "
                                         f"{need:g} requested")
    l = LeaveRequest(staff_id=staff.id, station_id=staff.station_id, leave_type=t.code, start_date=start, end_date=end,
                     reason=reason, days=days, approver_user_id=staff.manager_user_id, applied_via=via)
    db.add(l)
    db.flush()
    write_log(db, actor, "leave_apply", "LeaveRequest", l.id, staff.station_id, t.code,
              {"staff_id": str(staff.id), "days": days, "via": via, "approver": str(staff.manager_user_id) if staff.manager_user_id else None})
    return l


def is_manager_of(p: Principal, l: LeaveRequest, staff: Staff) -> bool:
    return p.user is not None and p.user.id in {l.approver_user_id, staff.manager_user_id} - {None}


def can_decide(db: Session, p: Principal, l: LeaveRequest, staff: Staff) -> bool:
    if p.user is not None and staff.user_id == p.user.id:
        return False  # never approve your own leave
    if is_manager_of(p, l, staff):
        return True
    if not p.can("leave.approve"):
        return False
    if l.approver_user_id or staff.manager_user_id:
        return p.scope.is_global  # has a manager: only head-office admins may step in
    return scoped_staff(db, p).filter(Staff.id == staff.id).first() is not None  # no manager: station approvers


def decide(db: Session, p: Principal, l: LeaveRequest, status: str, note: str | None) -> LeaveRequest:
    staff = db.get(Staff, l.staff_id)
    if not can_decide(db, p, l, staff):
        raise HTTPException(403 if p.user and staff.user_id == p.user.id else 404,
                            "You cannot approve your own leave" if p.user and staff.user_id == p.user.id else "Leave not found")
    if l.status != "pending":
        raise HTTPException(409, f"Already {l.status}")
    note = (note or "").strip() or None
    if status == "rejected" and not note:
        raise HTTPException(422, "A reason is required to reject")
    l.status, l.decided_by, l.decided_at, l.decision_note = status, p.user.id if p.user else None, datetime.now(timezone.utc), note
    write_log(db, p.actor, f"leave_{status}", "LeaveRequest", l.id, l.station_id, note,
              {"staff_id": str(staff.id), "as_manager": is_manager_of(p, l, staff)})
    return l


def cancel(db: Session, actor: str, l: LeaveRequest) -> LeaveRequest:
    if l.status not in ("pending", "approved") or (l.status == "approved" and l.start_date <= date.today()):
        raise HTTPException(409, "Only pending leave, or approved leave that has not started, can be cancelled")
    l.status, l.decided_at = "cancelled", datetime.now(timezone.utc)
    write_log(db, actor, "leave_cancel", "LeaveRequest", l.id, l.station_id)
    return l


def manager_staff_ids(db: Session, user_id: uuid.UUID):
    return db.query(Staff.id).filter(Staff.manager_user_id == user_id)

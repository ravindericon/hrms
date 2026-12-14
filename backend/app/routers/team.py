"""Reporting-manager view (dashboard + app): my team and the leave waiting for my decision.
Any logged-in user can call it; what they see is limited to staff whose manager they are."""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app import leave_service as ls
from app import regularization_service as rs
from app.db import get_db
from app.deps import Principal, require_user
from app.models import LeaveRequest, RegularizationRequest, Staff, Station

router = APIRouter(prefix="/api/team", tags=["team"])


def _team_leave_q(db: Session, p: Principal):
    return (db.query(LeaveRequest, Staff).join(Staff, Staff.id == LeaveRequest.staff_id)
            .filter(or_(LeaveRequest.approver_user_id == p.user.id, Staff.manager_user_id == p.user.id),
                    Staff.user_id.is_distinct_from(p.user.id)))


def _team_reg_q(db: Session, p: Principal):
    return (db.query(RegularizationRequest, Staff).join(Staff, Staff.id == RegularizationRequest.staff_id)
            .filter(or_(RegularizationRequest.approver_user_id == p.user.id, Staff.manager_user_id == p.user.id),
                    Staff.user_id.is_distinct_from(p.user.id)))


@router.get("/summary")
def summary(db: Session = Depends(get_db), p: Principal = Depends(require_user())):
    team = db.query(Staff).filter(Staff.manager_user_id == p.user.id).count()
    pending = _team_leave_q(db, p).filter(LeaveRequest.status == "pending").count()
    pending_reg = _team_reg_q(db, p).filter(RegularizationRequest.status == "pending").count()
    return {"is_manager": team > 0 or pending > 0 or pending_reg > 0, "team_size": team, "pending_leave": pending,
            "pending_regularization": pending_reg}


@router.get("/staff")
def my_team(db: Session = Depends(get_db), p: Principal = Depends(require_user())):
    rows = (db.query(Staff, Station).join(Station, Station.id == Staff.station_id)
            .filter(Staff.manager_user_id == p.user.id).order_by(Staff.name).all())
    return [{"id": str(s.id), "name": s.name, "employee_code": s.employee_code, "status": s.status,
             "station_name": st.name, "contact_number": s.contact_number} for s, st in rows]


@router.get("/leave")
def team_leave(status: str = Query("pending", pattern="^(pending|decided|all)$"), limit: int = Query(100, le=500),
               db: Session = Depends(get_db), p: Principal = Depends(require_user())):
    q = _team_leave_q(db, p)
    if status == "pending":
        q = q.filter(LeaveRequest.status == "pending").order_by(LeaveRequest.start_date)
    else:
        if status == "decided":
            q = q.filter(LeaveRequest.status != "pending")
        q = q.order_by(LeaveRequest.created_at.desc())
    out = []
    for l, s in q.limit(limit).all():
        d = ls.leave_dict(db, l, s)
        if l.status == "pending":  # help the manager decide: what's left of this type after approving
            bal = next((b for b in ls.balances(db, s, l.start_date.year) if b["code"] == l.leave_type), None)
            d["balance_after"] = None if not bal or bal["remaining"] is None else bal["remaining"]
            d["quota"] = bal["annual_quota"] if bal else None
        out.append(d)
    return out


class DecideIn(BaseModel):
    status: str = Field(pattern="^(approved|rejected)$")
    reason: str | None = Field(default=None, max_length=256)


@router.post("/leave/{leave_id}/decide")
def decide(leave_id: uuid.UUID, body: DecideIn, db: Session = Depends(get_db), p: Principal = Depends(require_user())):
    l = db.get(LeaveRequest, leave_id)
    if not l:
        raise HTTPException(404, "Leave not found")
    ls.decide(db, p, l, body.status, body.reason)
    db.commit()
    return ls.leave_dict(db, l)


@router.get("/regularizations")
def team_regularizations(status: str = Query("pending", pattern="^(pending|decided|all)$"), limit: int = Query(100, le=500),
                         db: Session = Depends(get_db), p: Principal = Depends(require_user())):
    from app.regularization_service import _day_events
    q = _team_reg_q(db, p)
    if status == "pending":
        q = q.filter(RegularizationRequest.status == "pending").order_by(RegularizationRequest.date)
    else:
        if status == "decided":
            q = q.filter(RegularizationRequest.status != "pending")
        q = q.order_by(RegularizationRequest.created_at.desc())
    out = []
    for r, s in q.limit(limit).all():
        d = rs.reg_dict(db, r, s)
        if r.status == "pending":  # show the manager what the day looks like now
            d["day_punches"] = [{"punch_type": e.punch_type, "time": e.captured_at_local.strftime("%H:%M")}
                                for e in _day_events(db, s, r.date)]
        out.append(d)
    return out


@router.post("/regularizations/{req_id}/decide")
def decide_regularization(req_id: uuid.UUID, body: DecideIn, db: Session = Depends(get_db), p: Principal = Depends(require_user())):
    r = db.get(RegularizationRequest, req_id)
    if not r:
        raise HTTPException(404, "Request not found")
    rs.decide(db, p, r, body.status, body.reason)
    db.commit()
    return rs.reg_dict(db, r)

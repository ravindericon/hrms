import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import leave_service as ls
from app.audit import write_log
from app.db import get_db
from app.deps import Principal, get_principal, get_staff_in_scope, require, require_user, scoped_staff
from app.models import LeaveRequest, LeaveType, Staff

router = APIRouter(prefix="/api/leave", tags=["leave"])
types_router = APIRouter(prefix="/api/leave-types", tags=["leave"])


class LeaveIn(BaseModel):
    staff_id: uuid.UUID
    leave_type: str = Field(min_length=2, max_length=32)
    start_date: date
    end_date: date
    reason: str | None = Field(default=None, max_length=256)


class DecideIn(BaseModel):
    status: str = Field(pattern="^(approved|rejected)$")
    reason: str | None = Field(default=None, max_length=256)


@router.get("")
def list_leave(status: str | None = None, station_id: uuid.UUID | None = None, staff_id: uuid.UUID | None = None,
               limit: int = Query(200, le=1000), db: Session = Depends(get_db), p: Principal = Depends(require("leave.read"))):
    allowed = scoped_staff(db, p).with_entities(Staff.id)
    q = db.query(LeaveRequest, Staff).join(Staff, Staff.id == LeaveRequest.staff_id).filter(LeaveRequest.staff_id.in_(allowed.statement))
    if status:
        q = q.filter(LeaveRequest.status == status)
    if station_id:
        p.scope.require_station(station_id)
        q = q.filter(LeaveRequest.station_id == station_id)
    if staff_id:
        q = q.filter(LeaveRequest.staff_id == staff_id)
    rows = q.order_by(LeaveRequest.created_at.desc()).limit(limit).all()
    return [{**ls.leave_dict(db, l, s), "can_decide": l.status == "pending" and ls.can_decide(db, p, l, s)} for l, s in rows]


@router.post("", status_code=201)
def apply(body: LeaveIn, db: Session = Depends(get_db), p: Principal = Depends(require("leave.write"))):
    """Recorded by a supervisor on the staff member's behalf (e.g. a phone call). Same rules as the app."""
    s = get_staff_in_scope(db, p, body.staff_id)
    l = ls.apply(db, s, p.actor, body.leave_type, body.start_date, body.end_date, body.reason, "dashboard")
    db.commit()
    return ls.leave_dict(db, l, s)


@router.get("/balance/{staff_id}")
def staff_balance(staff_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require("leave.read"))):
    return ls.balances(db, get_staff_in_scope(db, p, staff_id))


@router.post("/{leave_id}/decide")
def decide(leave_id: uuid.UUID, body: DecideIn, db: Session = Depends(get_db), p: Principal = Depends(get_principal)):
    """The staff member's reporting manager, or any `leave.approve` holder over the station, may decide."""
    l = db.get(LeaveRequest, leave_id)
    if not l:
        raise HTTPException(404, "Leave not found")
    ls.decide(db, p, l, body.status, body.reason)
    db.commit()
    return ls.leave_dict(db, l)


@router.post("/{leave_id}/reconcile")
def reconcile(leave_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require("leave.approve"))):
    l = db.get(LeaveRequest, leave_id)
    if not l:
        raise HTTPException(404, "Leave not found")
    get_staff_in_scope(db, p, l.staff_id)
    l.reconciled = True
    write_log(db, p.actor, "leave_reconcile", "LeaveRequest", l.id, l.station_id)
    db.commit()
    return {"reconciled": True}


# ---------------------------------------------------------------- leave types (configuration)
class LeaveTypeIn(BaseModel):
    code: str = Field(min_length=2, max_length=32, pattern=r"^[a-z][a-z0-9_]*$")
    name: str = Field(min_length=2, max_length=64)
    annual_quota: float | None = Field(default=None, ge=0, le=366)
    requires_reason: bool = False
    description: str = Field(default="", max_length=256)
    sort_order: int = 0
    active: bool = True


@types_router.get("")
def list_types(include_inactive: bool = False, db: Session = Depends(get_db), _: Principal = Depends(get_principal)):
    q = db.query(LeaveType)
    if not include_inactive:
        q = q.filter(LeaveType.active.is_(True))
    return [ls.type_dict(t) for t in q.order_by(LeaveType.sort_order, LeaveType.name).all()]


@types_router.put("/{code}")
def upsert_type(code: str, body: LeaveTypeIn, db: Session = Depends(get_db), p: Principal = Depends(require_user("settings.manage"))):
    """Create or update. Types are never deleted (old requests refer to them) - set active=false instead."""
    if body.code != code:
        raise HTTPException(422, "code in path and body differ")
    t = db.get(LeaveType, code)
    if t is None:
        t = LeaveType(code=code)
        db.add(t)
    for k, v in body.model_dump(exclude={"code"}).items():
        setattr(t, k, v)
    write_log(db, p.actor, "leave_type_upsert", "LeaveType", code, detail=body.model_dump())
    db.commit()
    return ls.type_dict(t)

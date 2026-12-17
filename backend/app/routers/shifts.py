import re
import uuid
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import roster_service, settings_service
from app.audit import write_log
from app.db import get_db
from app.deps import Principal, get_staff_in_scope, require, scoped_staff
from app.models import LeaveRequest, NozzleAllotment, RosterPolicy, Shift, ShiftAssignment, Staff, Station

router = APIRouter(prefix="/api", tags=["shifts"])
HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class ShiftIn(BaseModel):
    station_id: uuid.UUID | None = None   # None = company-wide shift
    name: str = Field(min_length=1, max_length=64)
    start_time: str
    end_time: str
    status: str = Field(default="active", pattern="^(active|inactive)$")
    grace_minutes: int = Field(default=15, ge=0, le=240)
    full_day_minutes: int = Field(default=540, ge=30, le=1440)
    half_day_minutes: int = Field(default=270, ge=0, le=1440)
    weekly_offs: list[int] = Field(default_factory=lambda: [6])

    @field_validator("weekly_offs")
    @classmethod
    def offs(cls, v):
        if any(d < 0 or d > 6 for d in v):
            raise ValueError("weekly_offs are weekdays 0 (Mon) .. 6 (Sun)")
        return sorted(set(v))

    @field_validator("start_time", "end_time")
    @classmethod
    def hhmm(cls, v):
        if not HHMM.match(v):
            raise ValueError("must be HH:MM")
        return v


def _shift(s: Shift, members: int | None = None) -> dict:
    return {"id": str(s.id), "station_id": str(s.station_id) if s.station_id else None, "name": s.name,
            "start_time": s.start_time, "end_time": s.end_time, "status": s.status, "grace_minutes": s.grace_minutes,
            "full_day_minutes": s.full_day_minutes, "half_day_minutes": s.half_day_minutes,
            "weekly_offs": s.weekly_offs or [], "members": members}


def _station_in_scope(db: Session, p: Principal, station_id: uuid.UUID) -> Station:
    st = db.get(Station, station_id)
    if not st or not p.scope.allows_station(station_id):
        raise HTTPException(404, "Invalid station_id")
    return st


@router.get("/shifts")
def list_shifts(station_id: uuid.UUID | None = None, db: Session = Depends(get_db), p: Principal = Depends(require("shifts.read"))):
    from sqlalchemy import func, or_
    q = db.query(Shift).order_by(Shift.station_id.nulls_first(), Shift.start_time)
    f = p.scope.station_filter(Shift.station_id)
    if f is not None:
        q = q.filter(or_(f, Shift.station_id.is_(None)))   # company-wide shifts are visible to everyone
    if station_id:
        q = q.filter(or_(Shift.station_id == station_id, Shift.station_id.is_(None)))
    counts = dict(db.query(Staff.shift_id, func.count()).filter(Staff.shift_id.isnot(None)).group_by(Staff.shift_id).all())
    return [_shift(s, counts.get(s.id, 0)) for s in q.all()]


@router.post("/shifts", status_code=201)
def create_shift(body: ShiftIn, db: Session = Depends(get_db), p: Principal = Depends(require("shifts.write"))):
    if body.station_id:
        _station_in_scope(db, p, body.station_id)
    elif not p.scope.is_global:
        raise HTTPException(403, "Only company-wide admins can create company-wide shifts")
    _check_rules(body)
    s = Shift(**body.model_dump())
    db.add(s)
    db.flush()
    write_log(db, p.actor, "shift_create", "Shift", s.id, s.station_id, s.name)
    db.commit()
    return _shift(s)


class AssignShiftIn(BaseModel):
    staff_ids: list[uuid.UUID] = Field(min_length=1, max_length=500)
    shift_id: uuid.UUID | None = None


@router.put("/shifts/assign")
def assign_shift(body: AssignShiftIn, db: Session = Depends(get_db), p: Principal = Depends(require("shifts.write"))):
    """Set the default shift of many employees (None = branch / company default)."""
    sh = db.get(Shift, body.shift_id) if body.shift_id else None
    if body.shift_id and (not sh or sh.status != "active"):
        raise HTTPException(422, "Unknown or inactive shift")
    changed = 0
    for sid in body.staff_ids:
        st = get_staff_in_scope(db, p, sid)
        if sh and sh.station_id and sh.station_id != st.station_id:
            raise HTTPException(422, f"{st.name} works at another branch than this shift")
        if st.shift_id != body.shift_id:
            write_log(db, p.actor, "staff_shift_set", "Staff", st.id, st.station_id,
                      detail={"from": str(st.shift_id) if st.shift_id else None, "to": str(body.shift_id) if body.shift_id else None})
            st.shift_id = body.shift_id
            changed += 1
    db.commit()
    return {"changed": changed}


@router.put("/shifts/{shift_id}")
def update_shift(shift_id: uuid.UUID, body: ShiftIn, db: Session = Depends(get_db), p: Principal = Depends(require("shifts.write"))):
    s = db.get(Shift, shift_id)
    if not s or (s.station_id and not p.scope.allows_station(s.station_id)) or (s.station_id is None and not p.scope.is_global):
        raise HTTPException(404, "Shift not found")
    if body.station_id != s.station_id:
        raise HTTPException(422, "station_id cannot change")
    _check_rules(body)
    for k, v in body.model_dump().items():
        setattr(s, k, v)
    write_log(db, p.actor, "shift_update", "Shift", s.id, s.station_id, s.name)
    db.commit()
    return _shift(s)


def _check_rules(body: ShiftIn) -> None:
    if body.half_day_minutes >= body.full_day_minutes:
        raise HTTPException(422, "Half-day hours must be less than full-day hours")


# ---- roster policy
class PolicyIn(BaseModel):
    station_id: uuid.UUID
    name: str = "Default"
    rotation_days: int = Field(default=7, ge=1, le=60)
    max_consecutive_same_shift: int = Field(default=7, ge=1)
    max_consecutive_same_nozzle: int = Field(default=3, ge=1)
    weekly_off_weekday: int | None = Field(default=None, ge=0, le=6)
    nozzle_count: int = Field(default=0, ge=0, le=60)
    auto_generate: bool = False
    horizon_days: int = Field(default=14, ge=1, le=60)


def _policy(r: RosterPolicy) -> dict:
    return {"id": str(r.id), "station_id": str(r.station_id), "name": r.name, "rotation_days": r.rotation_days,
            "max_consecutive_same_shift": r.max_consecutive_same_shift, "max_consecutive_same_nozzle": r.max_consecutive_same_nozzle,
            "weekly_off_weekday": r.weekly_off_weekday, "active": r.active, "nozzle_count": r.nozzle_count,
            "auto_generate": r.auto_generate, "horizon_days": r.horizon_days}


@router.get("/roster-policies")
def list_policies(station_id: uuid.UUID | None = None, db: Session = Depends(get_db), p: Principal = Depends(require("shifts.read"))):
    q = db.query(RosterPolicy)
    f = p.scope.station_filter(RosterPolicy.station_id)
    if f is not None:
        q = q.filter(f)
    if station_id:
        q = q.filter(RosterPolicy.station_id == station_id)
    return [_policy(r) for r in q.all()]


@router.put("/roster-policies")
def upsert_policy(body: PolicyIn, db: Session = Depends(get_db), p: Principal = Depends(require("shifts.write"))):
    _station_in_scope(db, p, body.station_id)
    r = db.query(RosterPolicy).filter(RosterPolicy.station_id == body.station_id, RosterPolicy.active.is_(True)).first()
    if r:
        for k, v in body.model_dump().items():
            setattr(r, k, v)
    else:
        r = RosterPolicy(**body.model_dump())
        db.add(r)
    db.flush()
    write_log(db, p.actor, "roster_policy_update", "RosterPolicy", r.id, r.station_id, detail=body.model_dump(mode="json"))
    db.commit()
    return _policy(r)


class GenerateIn(BaseModel):
    station_id: uuid.UUID
    start: date
    end: date


@router.post("/roster/generate")
def generate(body: GenerateIn, db: Session = Depends(get_db), p: Principal = Depends(require("roster.generate"))):
    st = _station_in_scope(db, p, body.station_id)
    policy = db.query(RosterPolicy).filter(RosterPolicy.station_id == st.id, RosterPolicy.active.is_(True)).first()
    if not policy:
        policy = RosterPolicy(station_id=st.id)  # transient defaults
    try:
        res = roster_service.generate_roster(db, st, body.start, body.end, policy)
    except ValueError as e:
        db.rollback()
        raise HTTPException(422, str(e))
    write_log(db, p.actor, "roster_generate", "Station", st.id, st.id, detail={**res, "start": str(body.start), "end": str(body.end)})
    db.commit()
    return res


# ---- manual assignments
class AssignIn(BaseModel):
    staff_id: uuid.UUID
    shift_id: uuid.UUID
    date: date


@router.get("/assignments")
def list_assignments(station_id: uuid.UUID | None = None, date_from: date | None = None, date_to: date | None = None,
                     limit: int = Query(500, le=5000), db: Session = Depends(get_db), p: Principal = Depends(require("shifts.read"))):
    allowed = scoped_staff(db, p).with_entities(Staff.id)
    q = db.query(ShiftAssignment, Staff, Shift).join(Staff, Staff.id == ShiftAssignment.staff_id).join(Shift, Shift.id == ShiftAssignment.shift_id)
    q = q.filter(ShiftAssignment.staff_id.in_(allowed.statement))
    if station_id:
        p.scope.require_station(station_id)
        q = q.filter(ShiftAssignment.station_id == station_id)
    if date_from:
        q = q.filter(ShiftAssignment.date >= date_from)
    if date_to:
        q = q.filter(ShiftAssignment.date <= date_to)
    return [{"id": str(a.id), "date": a.date, "staff_id": str(a.staff_id), "staff_name": s.name, "employee_code": s.employee_code,
             "shift_id": str(a.shift_id), "shift_name": sh.name, "generated_by": a.generated_by}
            for a, s, sh in q.order_by(ShiftAssignment.date, Shift.start_time).limit(limit).all()]


@router.post("/assignments", status_code=201)
def assign(body: AssignIn, db: Session = Depends(get_db), p: Principal = Depends(require("shifts.write"))):
    """Manual override: replaces any existing (auto or manual) assignment of that staff on that date; never auto-overwritten."""
    s = get_staff_in_scope(db, p, body.staff_id)
    sh = db.get(Shift, body.shift_id)
    if not sh or sh.station_id not in (None, s.station_id):
        raise HTTPException(422, "Shift does not belong to the staff member's station")
    db.query(ShiftAssignment).filter(ShiftAssignment.staff_id == s.id, ShiftAssignment.date == body.date).delete()
    a = ShiftAssignment(staff_id=s.id, shift_id=sh.id, station_id=s.station_id, date=body.date, generated_by="manual")
    db.add(a)
    db.flush()
    write_log(db, p.actor, "assignment_manual", "ShiftAssignment", a.id, s.station_id, detail={"date": str(body.date), "shift": sh.name})
    db.commit()
    return {"id": str(a.id)}


@router.delete("/assignments/{assignment_id}")
def unassign(assignment_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require("shifts.write"))):
    a = db.get(ShiftAssignment, assignment_id)
    if not a or not p.scope.allows_station(a.station_id):
        raise HTTPException(404, "Assignment not found")
    write_log(db, p.actor, "assignment_delete", "ShiftAssignment", a.id, a.station_id)
    db.delete(a)
    db.commit()
    return {"deleted": True}


# ---- nozzle allotments
class NozzleIn(BaseModel):
    staff_id: uuid.UUID
    shift_id: uuid.UUID
    nozzle_number: str = Field(min_length=1, max_length=16)
    date: date


@router.post("/nozzles", status_code=201)
def allot_nozzle(body: NozzleIn, db: Session = Depends(get_db), p: Principal = Depends(require("shifts.write"))):
    s = get_staff_in_scope(db, p, body.staff_id)
    sh = db.get(Shift, body.shift_id)
    if not sh or sh.station_id not in (None, s.station_id):
        raise HTTPException(422, "Shift does not belong to the staff member's station")
    # a manual allotment replaces whatever that person had that day (auto or manual)
    db.query(NozzleAllotment).filter(NozzleAllotment.staff_id == s.id, NozzleAllotment.date == body.date).delete()
    n = NozzleAllotment(station_id=s.station_id, staff_id=s.id, shift_id=sh.id, nozzle_number=body.nozzle_number,
                        date=body.date, generated_by="manual")
    db.add(n)
    db.flush()
    write_log(db, p.actor, "nozzle_allot", "NozzleAllotment", n.id, s.station_id, detail={"nozzle": body.nozzle_number})
    db.commit()
    return {"id": str(n.id)}


@router.delete("/nozzles/{allotment_id}")
def remove_nozzle(allotment_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require("shifts.write"))):
    n = db.get(NozzleAllotment, allotment_id)
    if not n or not p.scope.allows_station(n.station_id):
        raise HTTPException(404, "Allotment not found")
    write_log(db, p.actor, "nozzle_remove", "NozzleAllotment", n.id, n.station_id)
    db.delete(n)
    db.commit()
    return {"deleted": True}


@router.get("/roster/grid")
def roster_grid(station_id: uuid.UUID, start: date, end: date, db: Session = Depends(get_db),
                p: Principal = Depends(require("shifts.read"))):
    """Everything the roster screen needs for one branch and date range: staff rows x dates, each cell with the shift
    (auto/manual), nozzle and leave; the branch's shifts and policy; and repetitive shift/nozzle flags."""
    st = _station_in_scope(db, p, station_id)
    if end < start or (end - start).days > 62:
        raise HTTPException(422, "Range must be 1..63 days")
    staff = (scoped_staff(db, p).filter(Staff.station_id == st.id, Staff.status == "active").order_by(Staff.name).all())
    ids = [s.id for s in staff]
    shifts = roster_service.station_shifts(db, st.id)
    assigns = (db.query(ShiftAssignment).filter(ShiftAssignment.station_id == st.id, ShiftAssignment.date >= start,
                                                ShiftAssignment.date <= end).all())
    nozzles = (db.query(NozzleAllotment).filter(NozzleAllotment.station_id == st.id, NozzleAllotment.date >= start,
                                                NozzleAllotment.date <= end).all())
    leaves = (db.query(LeaveRequest).filter(LeaveRequest.staff_id.in_(ids), LeaveRequest.status == "approved",
                                            LeaveRequest.end_date >= start, LeaveRequest.start_date <= end).all()) if ids else []
    cells: dict = {}
    for a in assigns:
        cells.setdefault(f"{a.staff_id}|{a.date}", {})["shift"] = {"assignment_id": str(a.id), "shift_id": str(a.shift_id),
                                                                  "generated_by": a.generated_by}
    for n in nozzles:
        cells.setdefault(f"{n.staff_id}|{n.date}", {})["nozzle"] = {"id": str(n.id), "number": n.nozzle_number,
                                                                   "generated_by": n.generated_by}
    for lv in leaves:
        d = max(lv.start_date, start)
        while d <= min(lv.end_date, end):
            cells.setdefault(f"{lv.staff_id}|{d}", {})["leave"] = lv.leave_type
            d += timedelta(days=1)
    policy = db.query(RosterPolicy).filter(RosterPolicy.station_id == st.id, RosterPolicy.active.is_(True)).first()
    shift_thr = int(settings_service.get(db, "repetitive_shift_threshold", st))
    noz_thr = int(settings_service.get(db, "repetitive_nozzle_threshold", st))
    allowed = set(ids)
    flags = ([{"staff_id": str(sid), "kind": "shift", "value": next((s.name for s in shifts if s.id == k), str(k)), "days": n,
               "from": a, "to": b} for sid, k, n, a, b in roster_service.repetitive_shifts(db, [st.id], start, end, shift_thr)
              if sid in allowed]
             + [{"staff_id": str(sid), "kind": "nozzle", "value": k, "days": n, "from": a, "to": b}
                for sid, k, n, a, b in roster_service.repetitive_nozzles(db, [st.id], start, end, noz_thr) if sid in allowed])
    return {"station": {"id": str(st.id), "code": st.code, "name": st.name},
            "dates": [start + timedelta(days=i) for i in range((end - start).days + 1)],
            "staff": [{"id": str(s.id), "name": s.name, "employee_code": s.employee_code} for s in staff],
            "shifts": [{"id": str(s.id), "name": s.name, "start_time": s.start_time, "end_time": s.end_time} for s in shifts],
            "cells": cells, "policy": _policy(policy) if policy else None, "flags": flags,
            "thresholds": {"shift": shift_thr, "nozzle": noz_thr}}

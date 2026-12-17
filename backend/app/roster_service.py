"""Policy-based roster automation + repetitive shift/nozzle detection."""
from collections import defaultdict
from datetime import date, timedelta
from uuid import UUID

from sqlalchemy.orm import Session

from sqlalchemy import or_

from app.models import LeaveRequest, NozzleAllotment, RosterPolicy, Shift, ShiftAssignment, Staff, Station


def station_shifts(db: Session, station_id) -> list[Shift]:
    """Active shifts usable at a branch: its own plus company-wide ones (station_id NULL)."""
    return (db.query(Shift).filter(or_(Shift.station_id == station_id, Shift.station_id.is_(None)), Shift.status == "active")
            .order_by(Shift.start_time).all())


def generate_roster(db: Session, station: Station, start: date, end: date, policy: RosterPolicy) -> dict:
    """Rotate active staff across the station's active shifts every `policy.rotation_days`.
    Manual assignments are never overwritten; approved leave and the weekly-off day are skipped."""
    if end < start or (end - start).days > 92:
        raise ValueError("range must be 1..93 days")
    shifts = station_shifts(db, station.id)
    if not shifts:
        raise ValueError("No active shifts for this branch - create one under Shifts")
    staff = db.query(Staff).filter(Staff.station_id == station.id, Staff.status == "active").order_by(Staff.employee_code).all()
    leaves = db.query(LeaveRequest).filter(LeaveRequest.station_id == station.id, LeaveRequest.status == "approved",
                                           LeaveRequest.end_date >= start, LeaveRequest.start_date <= end).all()
    on_leave: dict[UUID, list] = defaultdict(list)
    for lv in leaves:
        on_leave[lv.staff_id].append((lv.start_date, lv.end_date))
    existing = db.query(ShiftAssignment).filter(ShiftAssignment.station_id == station.id, ShiftAssignment.date >= start,
                                                ShiftAssignment.date <= end).all()
    manual = {(a.staff_id, a.date) for a in existing if a.generated_by == "manual"}
    # replace previous auto assignments in range (regeneration is idempotent)
    for a in existing:
        if a.generated_by == "auto":
            db.delete(a)
    db.flush()
    epoch = date(2020, 1, 6)
    created = skipped = 0
    n = len(shifts)
    for d in (start + timedelta(days=i) for i in range((end - start).days + 1)):
        if policy.weekly_off_weekday is not None and d.weekday() == policy.weekly_off_weekday:
            continue
        block = ((d - epoch).days // max(policy.rotation_days, 1))
        for idx, s in enumerate(staff):
            if (s.id, d) in manual or any(a <= d <= b for a, b in on_leave.get(s.id, [])):
                skipped += 1
                continue
            shift = shifts[(idx + block) % n]
            db.add(ShiftAssignment(staff_id=s.id, shift_id=shift.id, station_id=station.id, date=d, generated_by="auto"))
            created += 1
    db.flush()
    nozzles = allot_nozzles(db, station, start, end, policy)
    return {"created": created, "skipped": skipped, "staff": len(staff), "shifts": n, "nozzles_allotted": nozzles}


def allot_nozzles(db: Session, station: Station, start: date, end: date, policy: RosterPolicy) -> int:
    """Rotate staff over nozzles 1..policy.nozzle_count within each shift, moving everyone to the next nozzle after
    `max_consecutive_same_nozzle` days (so nobody stays on one nozzle longer than policy allows).
    Manual allotments are kept; previous auto allotments in the range are replaced."""
    count = int(policy.nozzle_count or 0)
    existing = db.query(NozzleAllotment).filter(NozzleAllotment.station_id == station.id, NozzleAllotment.date >= start,
                                                NozzleAllotment.date <= end).all()
    manual = {(a.staff_id, a.date) for a in existing if a.generated_by == "manual"}
    for a in existing:
        if a.generated_by == "auto":
            db.delete(a)
    db.flush()
    if count <= 0:
        return 0
    k = max(int(policy.max_consecutive_same_nozzle or 1), 1)
    rows = (db.query(ShiftAssignment, Staff).join(Staff, Staff.id == ShiftAssignment.staff_id)
            .filter(ShiftAssignment.station_id == station.id, ShiftAssignment.date >= start, ShiftAssignment.date <= end)
            .order_by(ShiftAssignment.date, Staff.employee_code).all())
    groups: dict[tuple, list] = defaultdict(list)
    for a, st in rows:
        groups[(a.date, a.shift_id)].append(st)
    epoch = date(2020, 1, 6)
    made = 0
    for (d, shift_id), people in groups.items():
        taken = {a.nozzle_number for a in existing if a.generated_by == "manual" and a.date == d and a.shift_id == shift_id}
        free = [str(i) for i in range(1, count + 1) if str(i) not in taken]
        block = (d - epoch).days // k
        for idx, st in enumerate(p for p in people if (p.id, d) not in manual):
            if idx >= len(free):
                break  # more people than nozzles on this shift: the rest are relievers
            db.add(NozzleAllotment(station_id=station.id, staff_id=st.id, shift_id=shift_id, date=d,
                                   nozzle_number=free[(idx + block) % len(free)], generated_by="auto"))
            made += 1
    return made


def longest_runs(items: list[tuple[date, str]]) -> tuple[str, int, date, date] | None:
    """items: (date, key) sorted. Returns the longest run of consecutive days (by calendar) with same key."""
    best = None
    cur_key, cur_start, prev, length = None, None, None, 0
    for d, k in items:
        if k == cur_key and prev is not None and (d - prev).days <= 1:
            length += 1
        else:
            cur_key, cur_start, length = k, d, 1
        prev = d
        if best is None or length > best[1]:
            best = (k, length, cur_start, d)
    return best


def repetitive_shifts(db: Session, station_ids, start: date, end: date, threshold: int):
    q = db.query(ShiftAssignment).filter(ShiftAssignment.date >= start, ShiftAssignment.date <= end)
    if station_ids is not None:
        q = q.filter(ShiftAssignment.station_id.in_(station_ids))
    by_staff: dict[UUID, list] = defaultdict(list)
    for a in q.order_by(ShiftAssignment.date).all():
        by_staff[a.staff_id].append((a.date, a.shift_id))
    out = []
    for sid, items in by_staff.items():
        run = longest_runs(items)
        if run and run[1] >= threshold:
            out.append((sid, *run))
    return out


def repetitive_nozzles(db: Session, station_ids, start: date, end: date, threshold: int):
    q = db.query(NozzleAllotment).filter(NozzleAllotment.date >= start, NozzleAllotment.date <= end)
    if station_ids is not None:
        q = q.filter(NozzleAllotment.station_id.in_(station_ids))
    by_staff: dict[UUID, list] = defaultdict(list)
    for a in q.order_by(NozzleAllotment.date).all():
        by_staff[a.staff_id].append((a.date, a.nozzle_number))
    out = []
    for sid, items in by_staff.items():
        run = longest_runs(items)
        if run and run[1] >= threshold:
            out.append((sid, *run))
    return out

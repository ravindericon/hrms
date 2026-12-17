from calendar import monthrange
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import func
from sqlalchemy.orm import Session

from app import roster_service, settings_service, staff_fields
from app.deps import Principal, scoped_staff
from app.models import (AttendanceEvent, AuditAttendanceRequest, AuditLog, ControlRoom, LeaveRequest, MusterRollEntry, Shift,
                        ShiftAssignment, Staff, StaffDocument, Station, User, Vendor)
from app.reports import ReportResult, report


@dataclass
class Ctx:
    db: Session
    p: Principal
    station_id: UUID | None
    start: date
    end: date
    period: str


def staff_q(c: Ctx):
    q = scoped_staff(c.db, c.p)
    return q.filter(Staff.station_id == c.station_id) if c.station_id else q


def station_names(db: Session) -> dict:
    return {s.id: s.name for s in db.query(Station).all()}


def vendor_names(db: Session) -> dict:
    return {v.id: v.name for v in db.query(Vendor).all()}


def punches(c: Ctx, staff_ids, start: date, end: date):
    """Accepted punches grouped {staff_id: {local_date: [(local_dt, type, method, geo_ok)]}}."""
    out: dict = defaultdict(lambda: defaultdict(list))
    if not staff_ids:
        return out
    lo = datetime.combine(start, datetime.min.time())
    hi = datetime.combine(end + timedelta(days=1), datetime.min.time())
    rows = (c.db.query(AttendanceEvent).filter(AttendanceEvent.staff_id.in_(staff_ids), AttendanceEvent.status == "accepted",
                                              AttendanceEvent.captured_at_local >= lo, AttendanceEvent.captured_at_local < hi)
            .order_by(AttendanceEvent.captured_at_local).all())
    for e in rows:
        out[e.staff_id][e.captured_at_local.date()].append((e.captured_at_local, e.punch_type, e.capture_method, e.geo_fence_result))
    return out


def day_hours(events) -> float:
    total, open_in = 0.0, None
    for dt, typ, *_ in events:
        if typ == "in" and open_in is None:
            open_in = dt
        elif typ == "out" and open_in is not None:
            total += (dt - open_in).total_seconds() / 3600
            open_in = None
    return total


def _days(a: date, b: date) -> int:
    return (b - a).days + 1


def _overlap(a1: date, a2: date, b1: date, b2: date) -> int:
    lo, hi = max(a1, b1), min(a2, b2)
    return max(0, (hi - lo).days + 1)


# 1 --------------------------------------------------------------------------------------------------------------
@report("station_staff", "Station-wise Staff Report (Punch In/Out)", "Per-staff punches, hours and attendance analytics.",
        ["station_id", "from", "to"])
def station_staff(c: Ctx) -> ReportResult:
    staff = staff_q(c).order_by(Staff.station_id, Staff.name).all()
    pun = punches(c, [s.id for s in staff], c.start, c.end)
    sn, vn = station_names(c.db), vendor_names(c.db)
    stn = {x.id: x for x in c.db.query(Station).all()}
    crs = {x.id: x.name for x in c.db.query(ControlRoom).all()}
    amos = {u.id: u.name for u in c.db.query(User).filter(User.id.in_([x.amo_user_id for x in stn.values() if x.amo_user_id] or [None])).all()}
    extra = [d for d in staff_fields.active_defs(c.db) if d.show_in_list]
    rows, tot_h, tot_p = [], 0.0, 0
    for s in staff:
        days = pun.get(s.id, {})
        hrs = sum(day_hours(ev) for ev in days.values())
        n_punch = sum(len(ev) for ev in days.values())
        first_in = min((ev[0][0] for ev in days.values() if ev), default=None)
        last = max((ev[-1][0] for ev in days.values() if ev), default=None)
        st = stn.get(s.station_id)
        rows.append([sn.get(s.station_id), crs.get(st.control_room_id, "-") if st else "-", amos.get(st.amo_user_id, "-") if st else "-",
                     s.employee_code, s.name, vn.get(s.vendor_id, "-"), s.status, len(days), n_punch,
                     round(hrs, 2), round(hrs / len(days), 2) if days else 0, first_in, last,
                     *[(s.custom_fields or {}).get(d.key, "") for d in extra]])
        tot_h += hrs
        tot_p += len(days)
    span = _days(c.start, c.end)
    return ReportResult(["Station", "Control Room", "AMO", "Emp Code", "Name", "Vendor", "Status", "Days Present", "Punches", "Total Hours",
                         "Avg Hours/Day", "First Punch", "Last Punch", *[d.label for d in extra]], rows,
                        {"Staff": len(staff), "Period": f"{c.start} to {c.end}", "Total hours": round(tot_h, 2),
                         "Attendance %": round(100 * tot_p / (len(staff) * span), 1) if staff else 0})


# 2 --------------------------------------------------------------------------------------------------------------
@report("outdoor_duty", "Outdoor Duty Report", "Approved outdoor-duty leave with mobile punches/hours during the duty.",
        ["station_id", "from", "to"])
def outdoor_duty(c: Ctx) -> ReportResult:
    ids = [s.id for s in staff_q(c).all()]
    lvs = (c.db.query(LeaveRequest).filter(LeaveRequest.staff_id.in_(ids), LeaveRequest.leave_type == "outdoor_duty",
                                           LeaveRequest.status == "approved", LeaveRequest.end_date >= c.start,
                                           LeaveRequest.start_date <= c.end).order_by(LeaveRequest.start_date).all()) if ids else []
    names = {s.id: s for s in staff_q(c).all()}
    pun = punches(c, ids, c.start, c.end)
    rows, tot_days, tot_h = [], 0, 0.0
    for lv in lvs:
        s = names[lv.staff_id]
        d0, d1 = max(lv.start_date, c.start), min(lv.end_date, c.end)
        ev_days = [pun.get(lv.staff_id, {}).get(d0 + timedelta(days=i), []) for i in range(_days(d0, d1))]
        hrs = sum(day_hours(e) for e in ev_days)
        mobile = sum(1 for e in ev_days for x in e if x[2] == "mobile")
        outside = sum(1 for e in ev_days for x in e if x[3] is False)
        rows.append([s.employee_code, s.name, lv.start_date, lv.end_date, _days(d0, d1), sum(1 for e in ev_days if e), mobile,
                     round(hrs, 2), outside, lv.reason or ""])
        tot_days += _days(d0, d1)
        tot_h += hrs
    return ReportResult(["Emp Code", "Name", "From", "To", "Duty Days", "Days With Punches", "Mobile Punches", "Hours Logged",
                         "Punches Outside Fence", "Reason"], rows, {"Duty days": tot_days, "Hours logged": round(tot_h, 2)})


# 3 --------------------------------------------------------------------------------------------------------------
@report("leave", "Leave Report & Reconciliation", "Leave requests reconciled against actual punches.", ["station_id", "from", "to"])
def leave_report(c: Ctx) -> ReportResult:
    staff = {s.id: s for s in staff_q(c).all()}
    lvs = (c.db.query(LeaveRequest).filter(LeaveRequest.staff_id.in_(list(staff)), LeaveRequest.end_date >= c.start,
                                           LeaveRequest.start_date <= c.end).order_by(LeaveRequest.start_date).all()) if staff else []
    pun = punches(c, list(staff), c.start, c.end)
    rows, conflicts = [], 0
    for lv in lvs:
        s = staff[lv.staff_id]
        n = _days(lv.start_date, lv.end_date)
        clash = sorted(d for d in pun.get(lv.staff_id, {}) if lv.start_date <= d <= lv.end_date) if lv.status == "approved" and lv.leave_type != "outdoor_duty" else []
        verdict = "n/a" if lv.status != "approved" else ("CONFLICT: punched while on leave" if clash else "consistent")
        conflicts += 1 if clash else 0
        rows.append([s.employee_code, s.name, lv.leave_type, lv.start_date, lv.end_date, n, lv.status, "yes" if lv.reconciled else "no",
                     len(clash), verdict])
    return ReportResult(["Emp Code", "Name", "Type", "From", "To", "Days", "Status", "Reconciled Flag", "Punch Days During Leave",
                         "Reconciliation"], rows, {"Requests": len(rows), "Conflicts": conflicts})


# 4 --------------------------------------------------------------------------------------------------------------
@report("long_leave", "Long Leave Identification", "Staff on long approved leave or with long unexplained absence.", ["station_id"])
def long_leave(c: Ctx) -> ReportResult:
    thr = int(settings_service.get(c.db, "long_leave_days"))
    staff = {s.id: s for s in staff_q(c).filter(Staff.status.in_(["active", "pending_kyc"])).all()}
    rows = []
    today = date.today()
    lv = (c.db.query(LeaveRequest).filter(LeaveRequest.staff_id.in_(list(staff)), LeaveRequest.status == "approved",
                                          LeaveRequest.leave_type != "outdoor_duty").order_by(LeaveRequest.start_date).all()) if staff else []
    merged: dict = defaultdict(list)
    for l in lv:  # merge adjacent/overlapping leave ranges
        runs = merged[l.staff_id]
        if runs and l.start_date <= runs[-1][1] + timedelta(days=1):
            runs[-1][1] = max(runs[-1][1], l.end_date)
        else:
            runs.append([l.start_date, l.end_date])
    for sid, runs in merged.items():
        for a, b in runs:
            if _days(a, b) >= thr and b >= today - timedelta(days=60):
                s = staff[sid]
                rows.append([s.employee_code, s.name, "Approved leave", a, b, _days(a, b), "ongoing" if a <= today <= b else "past"])
    last = dict(c.db.query(AttendanceEvent.staff_id, func.max(AttendanceEvent.captured_at_local))
                .filter(AttendanceEvent.staff_id.in_(list(staff)), AttendanceEvent.status == "accepted").group_by(AttendanceEvent.staff_id).all()) if staff else {}
    on_leave_now = {sid for sid, runs in merged.items() for a, b in runs if a <= today <= b}
    for sid, s in staff.items():
        if s.status != "active" or sid in on_leave_now:
            continue
        ref = last.get(sid).date() if last.get(sid) else s.created_at.date()
        gap = (today - ref).days
        if gap >= thr:
            rows.append([s.employee_code, s.name, "No punches (unexplained)", ref, today, gap, "ongoing"])
    return ReportResult(["Emp Code", "Name", "Basis", "From", "To", "Days", "State"], rows,
                        {"Threshold (days)": thr, "Flagged": len(rows)})


# 5 --------------------------------------------------------------------------------------------------------------
@report("shift_schedule", "Shift Schedule & Roster Automation", "Assignments with auto/manual split and shift coverage.",
        ["station_id", "from", "to"])
def shift_schedule(c: Ctx) -> ReportResult:
    q = c.db.query(ShiftAssignment, Staff, Shift).join(Staff, Staff.id == ShiftAssignment.staff_id).join(Shift, Shift.id == ShiftAssignment.shift_id)
    q = q.filter(ShiftAssignment.date >= c.start, ShiftAssignment.date <= c.end)
    f = c.p.scope.station_filter(ShiftAssignment.station_id)
    if f is not None:
        q = q.filter(f)
    if c.p.scope.vendor_id:
        q = q.filter(Staff.vendor_id == c.p.scope.vendor_id)
    if c.station_id:
        q = q.filter(ShiftAssignment.station_id == c.station_id)
    sn = station_names(c.db)
    data = q.order_by(ShiftAssignment.date, Shift.start_time, Staff.name).all()
    auto = sum(1 for a, _, _ in data if a.generated_by == "auto")
    return ReportResult(["Date", "Station", "Shift", "Time", "Emp Code", "Staff", "Generated By"],
                        [[a.date, sn.get(a.station_id), sh.name, f"{sh.start_time}-{sh.end_time}", s.employee_code, s.name, a.generated_by]
                         for a, s, sh in data], {"Assignments": len(data), "Auto": auto, "Manual": len(data) - auto})


# 6 --------------------------------------------------------------------------------------------------------------
@report("blacklisting", "Blacklisting & Whitelisting Report", "Compliance actions taken, with actor and reason.", ["station_id", "from", "to"])
def blacklisting(c: Ctx) -> ReportResult:
    staff = {str(s.id): s for s in staff_q(c).all()}
    lo = datetime.combine(c.start, datetime.min.time(), tzinfo=timezone.utc)
    hi = datetime.combine(c.end + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)
    logs = (c.db.query(AuditLog).filter(AuditLog.action.in_(["staff_blacklist", "staff_whitelist"]), AuditLog.target_id.in_(list(staff)),
                                        AuditLog.timestamp >= lo, AuditLog.timestamp < hi).order_by(AuditLog.timestamp.desc()).all()) if staff else []
    from app.models import User
    users = {str(u.id): u.name for u in c.db.query(User).all()}
    sn = station_names(c.db)
    rows = [[l.timestamp, sn.get(l.station_id), staff[l.target_id].employee_code, staff[l.target_id].name,
             "Blacklisted" if l.action == "staff_blacklist" else "Whitelisted", users.get(l.actor_user_id, l.actor_user_id), l.reason or ""] for l in logs]
    return ReportResult(["When", "Station", "Emp Code", "Staff", "Action", "By", "Reason"], rows,
                        {"Currently blacklisted": sum(1 for s in staff.values() if s.status == "blacklisted"), "Actions in period": len(rows)})


# 7 --------------------------------------------------------------------------------------------------------------
@report("staff_productivity", "Staff Productivity Report", "Hours, punctuality, rejected punches and audit compliance.",
        ["station_id", "from", "to"])
def productivity(c: Ctx) -> ReportResult:
    staff = staff_q(c).filter(Staff.status == "active").order_by(Staff.name).all()
    ids = [s.id for s in staff]
    pun = punches(c, ids, c.start, c.end)
    shifts = {sh.id: sh for sh in c.db.query(Shift).all()}
    asg: dict = defaultdict(dict)
    for a in (c.db.query(ShiftAssignment).filter(ShiftAssignment.staff_id.in_(ids), ShiftAssignment.date >= c.start,
                                                 ShiftAssignment.date <= c.end).all() if ids else []):
        asg[a.staff_id][a.date] = shifts[a.shift_id]
    rej = dict(c.db.query(AttendanceEvent.staff_id, func.count()).filter(AttendanceEvent.staff_id.in_(ids), AttendanceEvent.status == "rejected",
                                                                           AttendanceEvent.captured_at_local >= datetime.combine(c.start, datetime.min.time()),
                                                                           AttendanceEvent.captured_at_local < datetime.combine(c.end + timedelta(days=1), datetime.min.time()))
               .group_by(AttendanceEvent.staff_id).all()) if ids else {}
    aud: dict = defaultdict(lambda: [0, 0])
    for sid, st in (c.db.query(AuditAttendanceRequest.staff_id, AuditAttendanceRequest.response_status)
                    .filter(AuditAttendanceRequest.staff_id.in_(ids)).all() if ids else []):
        aud[sid][1] += 1
        aud[sid][0] += st == "verified"
    rows = []
    for s in staff:
        days = pun.get(s.id, {})
        hrs = sum(day_hours(e) for e in days.values())
        scheduled = on_time = 0
        for d, ev in days.items():
            sh = asg[s.id].get(d)
            first_in = next((x[0] for x in ev if x[1] == "in"), None)
            if sh and first_in:
                scheduled += 1
                h, m = map(int, sh.start_time.split(":"))
                on_time += first_in <= datetime.combine(d, datetime.min.time()).replace(hour=h, minute=m) + timedelta(minutes=15)
        v, t = aud[s.id]
        rows.append([s.employee_code, s.name, len(days), round(hrs, 2), round(hrs / len(days), 2) if days else 0,
                     f"{round(100 * on_time / scheduled)}%" if scheduled else "n/a", rej.get(s.id, 0), f"{v}/{t}"])
    return ReportResult(["Emp Code", "Name", "Days Present", "Total Hours", "Avg Hours/Day", "On-time % (15m grace)", "Rejected Punches",
                         "Audits Verified"], rows, {"Staff": len(staff)})


# 8 --------------------------------------------------------------------------------------------------------------
@report("document_tracking", "Statutory Document Tracking", "KYC document status and expiry.", ["station_id"])
def document_tracking(c: Ctx) -> ReportResult:
    warn = int(settings_service.get(c.db, "doc_expiry_warn_days"))
    today = date.today()
    staff = staff_q(c).order_by(Staff.name).all()
    docs: dict = defaultdict(list)
    for d in (c.db.query(StaffDocument).filter(StaffDocument.staff_id.in_([s.id for s in staff])).all() if staff else []):
        docs[d.staff_id].append(d)
    rows, exp, soon = [], 0, 0
    for s in staff:
        if not docs[s.id]:
            rows.append([s.employee_code, s.name, "(none)", "-", None, None, "MISSING: no documents"])
        for d in docs[s.id]:
            left = (d.expiry_date - today).days if d.expiry_date else None
            flag = "ok"
            if d.status == "rejected":
                flag = "REJECTED"
            elif left is not None and left < 0:
                flag, exp = "EXPIRED", exp + 1
            elif left is not None and left <= warn:
                flag, soon = f"EXPIRING in {left}d", soon + 1
            elif d.status == "pending":
                flag = "pending verification"
            rows.append([s.employee_code, s.name, d.doc_type, d.status, d.expiry_date, left, flag])
    return ReportResult(["Emp Code", "Name", "Document", "Status", "Expiry", "Days Left", "Flag"], rows,
                        {"Expired": exp, f"Expiring within {warn}d": soon})


# 9 / 10 ---------------------------------------------------------------------------------------------------------
def _scope_ids(c: Ctx):
    if c.station_id:
        return [c.station_id]
    return None if c.p.scope.is_global else list(c.p.scope.station_ids) or [UUID(int=0)]


@report("repetitive_shift", "Repetitive Shift Report", "Staff on the same shift for consecutive days beyond policy.", ["station_id", "from", "to"])
def repetitive_shift(c: Ctx) -> ReportResult:
    thr = int(settings_service.get(c.db, "repetitive_shift_threshold"))
    allowed = {s.id: s for s in staff_q(c).all()}
    shifts = {s.id: s for s in c.db.query(Shift).all()}
    rows = [[allowed[sid].employee_code, allowed[sid].name, shifts[k].name, n, a, b]
            for sid, k, n, a, b in roster_service.repetitive_shifts(c.db, _scope_ids(c), c.start, c.end, thr) if sid in allowed]
    return ReportResult(["Emp Code", "Name", "Shift", "Consecutive Days", "From", "To"], sorted(rows, key=lambda r: -r[3]),
                        {"Threshold (days)": thr, "Flagged": len(rows)})


@report("repetitive_nozzle", "Repetitive Nozzle Report", "Staff on the same nozzle for consecutive days beyond policy.", ["station_id", "from", "to"])
def repetitive_nozzle(c: Ctx) -> ReportResult:
    thr = int(settings_service.get(c.db, "repetitive_nozzle_threshold"))
    allowed = {s.id: s for s in staff_q(c).all()}
    rows = [[allowed[sid].employee_code, allowed[sid].name, k, n, a, b]
            for sid, k, n, a, b in roster_service.repetitive_nozzles(c.db, _scope_ids(c), c.start, c.end, thr) if sid in allowed]
    return ReportResult(["Emp Code", "Name", "Nozzle", "Consecutive Days", "From", "To"], sorted(rows, key=lambda r: -r[3]),
                        {"Threshold (days)": thr, "Flagged": len(rows)})


# 11 -------------------------------------------------------------------------------------------------------------
def compute_muster(c: Ctx, period: str) -> list[dict]:
    y, m = map(int, period.split("-"))
    first, last = date(y, m, 1), date(y, m, monthrange(y, m)[1])
    through = min(last, date.today())
    staff = staff_q(c).filter(Staff.status.in_(["active", "blacklisted", "inactive"])).order_by(Staff.name).all()
    pun = punches(c, [s.id for s in staff], first, through)
    lv = (c.db.query(LeaveRequest).filter(LeaveRequest.staff_id.in_([s.id for s in staff]), LeaveRequest.status == "approved",
                                          LeaveRequest.end_date >= first, LeaveRequest.start_date <= through).all()) if staff else []
    leave_days: dict = defaultdict(set)
    for l in lv:
        for i in range(_days(l.start_date, l.end_date)):
            d = l.start_date + timedelta(days=i)
            if first <= d <= through:
                leave_days[l.staff_id].add(d)
    elapsed = _days(first, through) if through >= first else 0
    out = []
    for s in staff:
        present = {d for d, ev in pun.get(s.id, {}).items() if any(x[1] == "in" for x in ev)}
        on_leave = leave_days[s.id] - present
        out.append(dict(staff=s, present=len(present), leave=len(on_leave), absent=max(0, elapsed - len(present) - len(on_leave))))
    return out


@report("muster_roll", "Muster Roll", "Monthly present / leave / absent days per staff.", ["station_id", "period"])
def muster_roll(c: Ctx) -> ReportResult:
    sn = station_names(c.db)
    data = compute_muster(c, c.period)
    rows = [[sn.get(d["staff"].station_id), d["staff"].employee_code, d["staff"].name, d["present"], d["leave"], d["absent"]] for d in data]
    return ReportResult(["Station", "Emp Code", "Name", "Days Present", "Days On Leave", "Days Absent"], rows,
                        {"Period": c.period, "Staff": len(rows)})


def persist_muster(c: Ctx, period: str) -> int:
    n = 0
    for d in compute_muster(c, period):
        s = d["staff"]
        row = (c.db.query(MusterRollEntry).filter_by(station_id=s.station_id, period=period, staff_id=s.id).first())
        if row:
            row.days_present, row.days_absent, row.days_leave = d["present"], d["absent"], d["leave"]
            row.generated_at = datetime.now(timezone.utc)
        else:
            c.db.add(MusterRollEntry(station_id=s.station_id, period=period, staff_id=s.id, days_present=d["present"],
                                     days_absent=d["absent"], days_leave=d["leave"]))
        n += 1
    return n


# 12 -------------------------------------------------------------------------------------------------------------
@report("daily_attendance", "Daily Attendance & Late Coming", "Day-wise status per staff with shift, first in / last out, "
        "hours worked and minutes late (uses each person's shift rules).", ["station_id", "from", "to"])
def daily_attendance(c: Ctx) -> ReportResult:
    from app.attendance_rules import month_calendar
    if (c.end - c.start).days > 62:
        c = Ctx(c.db, c.p, c.station_id, c.end - timedelta(days=62), c.end, c.period)
    sn = station_names(c.db)
    staff = staff_q(c).filter(Staff.status.in_(["active", "inactive", "blacklisted"])).order_by(Staff.name).all()
    months, m = [], c.start.replace(day=1)
    while m <= c.end:
        months.append(m)
        m = (m + timedelta(days=32)).replace(day=1)
    rows, late_days, late_minutes, absent = [], 0, 0, 0
    for s in staff:
        for mo in months:
            for d in month_calendar(c.db, s, mo.year, mo.month)["days"]:
                day = date.fromisoformat(str(d["date"]))
                if not (c.start <= day <= c.end) or d["status"] in ("upcoming", "not_joined"):
                    continue
                late = d.get("late_by_minutes") or 0
                late_days += 1 if late > 0 else 0
                late_minutes += late
                absent += 1 if d["status"] == "absent" else 0
                rows.append([day, sn.get(s.station_id), s.employee_code, s.name, (d.get("shift") or {}).get("name"),
                             d["label"], d.get("first_in") or "-", d.get("last_out") or "-",
                             round((d.get("worked_minutes") or 0) / 60, 2), late or "-"])
    rows.sort(key=lambda r: (r[0], r[3]))
    return ReportResult(["Date", "Station", "Emp Code", "Name", "Shift", "Status", "First In", "Last Out", "Hours",
                         "Late (min)"], rows,
                        {"Staff": len(staff), "Late arrivals": late_days, "Total minutes late": late_minutes,
                         "Absent days": absent})

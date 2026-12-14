"""Attendance rules: turn a day's punches into a status, using the employee's shift.

Rules (per shift, configurable):
  * worked >= full_day_minutes (default 9 h)  -> PRESENT  (also when they came late: hours complete = full day)
  * worked >= half_day_minutes (default 4.5 h) -> HALF DAY
  * less                                        -> ABSENT
  * late flag: first IN after shift start + grace_minutes (default 15)
  * an IN with no OUT on a past day             -> MISSING PUNCH (counts as absent until regularized)
  * holiday / weekly off / approved leave take precedence over "absent"
Pay impact (loss of pay): absent 1, missing punch 1, half day 0.5, unpaid leave 1, everything else 0.
"""
import calendar as _cal
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy.orm import Session

from app import holiday_service
from app.attendance_service import station_tz
from app.models import (AttendanceEvent, LeaveRequest, LeaveType, RegularizationRequest, Shift, ShiftAssignment, Staff,
                        Station)

# An IN without an OUT is considered "still on duty" for this long (covers overnight shifts).
OPEN_SHIFT_HOURS = 20

STATUS_LABELS = {
    "present": "Present", "half_day": "Half day", "absent": "Absent", "missing_punch": "Missing punch",
    "leave": "On leave", "holiday": "Holiday", "weekly_off": "Weekly off", "in_progress": "On duty",
    "upcoming": "", "not_marked": "Not marked yet", "not_joined": "Before joining",
}
LOP_WEIGHT = {"absent": 1.0, "missing_punch": 1.0, "half_day": 0.5}


def work_days(events: list[AttendanceEvent], now: datetime) -> list[dict]:
    """Time worked per day from ACCEPTED punches (oldest first). Each IN pairs with the next OUT; the time belongs to
    the IN's local day (a night shift counts on the day it started). An IN with no OUT is `open` while within
    OPEN_SHIFT_HOURS (the client adds the running time), otherwise it is `missing_out` and adds nothing."""
    days: dict[date, dict] = {}

    def day(e: AttendanceEvent) -> dict:
        d = e.captured_at_local.date()
        return days.setdefault(d, {"date": d.isoformat(), "first_in": None, "last_out": None, "worked_seconds": 0,
                                   "sessions": 0, "open_since": None, "missing_out": False})

    open_in: AttendanceEvent | None = None
    for e in events:
        if e.status != "accepted":
            continue
        if e.punch_type == "in":
            if open_in is not None:  # two INs in a row (legacy data): the first one never got an OUT
                day(open_in)["missing_out"] = True
            open_in = e
            d = day(e)
            d["first_in"] = d["first_in"] or e.captured_at_local
        elif open_in is not None:
            d = day(open_in)
            d["worked_seconds"] += int((e.captured_at_utc - open_in.captured_at_utc).total_seconds())
            d["sessions"] += 1
            d["last_out"] = e.captured_at_local
            open_in = None
    if open_in is not None:
        d = day(open_in)
        if open_in.captured_at_utc >= now - timedelta(hours=OPEN_SHIFT_HOURS):
            d["open_since"] = open_in.captured_at_utc
        else:
            d["missing_out"] = True
    return sorted(days.values(), key=lambda d: d["date"], reverse=True)


@dataclass
class ShiftRule:
    id: str | None
    name: str
    start_time: str
    end_time: str
    grace_minutes: int = 15
    full_day_minutes: int = 540
    half_day_minutes: int = 270
    weekly_offs: list = field(default_factory=lambda: [6])

    @classmethod
    def of(cls, s: Shift) -> "ShiftRule":
        return cls(str(s.id), s.name, s.start_time, s.end_time, s.grace_minutes, s.full_day_minutes, s.half_day_minutes,
                   list(s.weekly_offs or []))

    def as_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "start_time": self.start_time, "end_time": self.end_time,
                "grace_minutes": self.grace_minutes, "full_day_minutes": self.full_day_minutes,
                "half_day_minutes": self.half_day_minutes, "weekly_offs": self.weekly_offs}


DEFAULT_SHIFT = ShiftRule(None, "General (default)", "09:30", "18:30")


def _hm(v: str) -> time:
    h, m = v.split(":")
    return time(int(h), int(m))


def staff_default_shift(db: Session, staff: Staff) -> ShiftRule:
    if staff.shift_id:
        s = db.get(Shift, staff.shift_id)
        if s:
            return ShiftRule.of(s)
    s = (db.query(Shift).filter(Shift.status == "active", Shift.station_id == staff.station_id)
         .order_by(Shift.start_time).first()
         or db.query(Shift).filter(Shift.status == "active", Shift.station_id.is_(None)).order_by(Shift.start_time).first())
    return ShiftRule.of(s) if s else DEFAULT_SHIFT


def joining_date(staff: Staff) -> date | None:
    v = (staff.custom_fields or {}).get("joining_date")
    try:
        return date.fromisoformat(v) if v else None
    except (TypeError, ValueError):
        return None


def month_calendar(db: Session, staff: Staff, year: int, month: int, now: datetime | None = None) -> dict:
    """Day-by-day attendance for one month + totals (used by the calendars and by payroll)."""
    now = now or datetime.now(timezone.utc)
    st = db.get(Station, staff.station_id)
    tz = station_tz(st)
    today = now.astimezone(tz).date()
    first, last = date(year, month, 1), date(year, month, _cal.monthrange(year, month)[1])
    default = staff_default_shift(db, staff)
    overrides = {a.date: a.shift_id for a in db.query(ShiftAssignment)
                 .filter(ShiftAssignment.staff_id == staff.id, ShiftAssignment.date >= first, ShiftAssignment.date <= last)}
    shift_cache: dict = {}

    def shift_on(d: date) -> ShiftRule:
        sid = overrides.get(d)
        if not sid:
            return default
        if sid not in shift_cache:
            s = db.get(Shift, sid)
            shift_cache[sid] = ShiftRule.of(s) if s else default
        return shift_cache[sid]

    start = datetime.combine(first, time.min)
    events = (db.query(AttendanceEvent)
              .filter(AttendanceEvent.staff_id == staff.id, AttendanceEvent.captured_at_local >= start - timedelta(hours=1),
                      AttendanceEvent.captured_at_local < datetime.combine(last + timedelta(days=1), time.min) + timedelta(hours=OPEN_SHIFT_HOURS))
              .order_by(AttendanceEvent.captured_at_utc).all())
    worked = {d["date"]: d for d in work_days(events, now)}
    punches: dict[str, list] = {}
    for e in events:
        if e.status == "accepted":
            punches.setdefault(e.captured_at_local.date().isoformat(), []).append({
                "punch_type": e.punch_type, "time": e.captured_at_local.strftime("%H:%M"),
                "regularized": (e.device_id or "").startswith("regularized:"), "method": e.capture_method})
    holidays = {h.date: h.name for h in holiday_service.for_staff(db, staff, first, last)}
    leaves = (db.query(LeaveRequest).filter(LeaveRequest.staff_id == staff.id, LeaveRequest.status == "approved",
                                            LeaveRequest.start_date <= last, LeaveRequest.end_date >= first).all())
    unpaid_types = {t.code for t in db.query(LeaveType).all() if t.code in ("unpaid",)}
    regs = {r.date: r.status for r in db.query(RegularizationRequest)
            .filter(RegularizationRequest.staff_id == staff.id, RegularizationRequest.date >= first,
                    RegularizationRequest.date <= last, RegularizationRequest.status == "pending")}
    joined = joining_date(staff)

    days, summary = [], {k: 0 for k in STATUS_LABELS}
    summary.update(late=0, worked_minutes=0, lop_days=0.0)
    d = first
    while d <= last:
        sh = shift_on(d)
        key = d.isoformat()
        w = worked.get(key)
        mins = int((w or {}).get("worked_seconds", 0) // 60)
        if w and w.get("open_since"):
            mins += int((now - w["open_since"]).total_seconds() // 60)
        lv = next((l for l in leaves if l.start_date <= d <= l.end_date), None)
        late_by = 0
        if w and w.get("first_in"):
            late_by = max(0, int((w["first_in"] - datetime.combine(d, _hm(sh.start_time))).total_seconds() // 60) - sh.grace_minutes)
        off = d.weekday() in (sh.weekly_offs or [])
        if joined and d < joined:
            status = "not_joined"
        elif d in holidays:
            status = "holiday"
        elif off:
            status = "weekly_off"
        elif lv and lv.leave_type != "outdoor_duty":
            status = "leave"
        elif d > today:
            status = "upcoming"
        elif w and w.get("open_since"):
            status = "in_progress"
        elif w and w.get("missing_out") and mins < sh.half_day_minutes:
            status = "missing_punch"
        elif mins >= sh.full_day_minutes:
            status = "present"
        elif mins >= sh.half_day_minutes:
            status = "half_day"
        elif d == today:
            status = "not_marked"   # the day isn't over yet
        else:
            status = "absent"
        lop = LOP_WEIGHT.get(status, 0.0)
        if status == "leave" and lv.leave_type in unpaid_types:
            lop = 1.0
        if status == "not_joined":
            lop = 1.0
        summary[status] = summary.get(status, 0) + 1
        summary["worked_minutes"] += mins
        summary["lop_days"] += lop
        if late_by and status in ("present", "half_day", "in_progress"):
            summary["late"] += 1
        days.append({
            "date": key, "weekday": d.strftime("%a"), "status": status, "label": STATUS_LABELS[status],
            "worked_minutes": mins, "late_by_minutes": late_by if status in ("present", "half_day", "in_progress") else 0,
            "first_in": w["first_in"].strftime("%H:%M") if w and w.get("first_in") else None,
            "last_out": w["last_out"].strftime("%H:%M") if w and w.get("last_out") else None,
            "punches": punches.get(key, []), "holiday": holidays.get(d),
            "leave_type": lv.leave_type if lv else None, "unpaid": lop == 1.0 and status == "leave",
            "lop": lop, "regularization_pending": d in regs,
            "can_regularize": status in ("absent", "missing_punch", "half_day") and d >= today - timedelta(days=30) and d not in regs,
            "shift": {"name": sh.name, "start_time": sh.start_time, "end_time": sh.end_time},
        })
        d += timedelta(days=1)
    dim = (last - first).days + 1
    summary["lop_days"] = round(summary["lop_days"], 1)
    summary["paid_days"] = round(dim - summary["lop_days"], 1)
    summary["days_in_month"] = dim
    return {"month": f"{year:04d}-{month:02d}", "shift": default.as_dict(), "days": days, "summary": summary}

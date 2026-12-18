"""Add HR demo data on top of the demo company (idempotent, does not wipe anything you created):
  * built-in roles get any new permissions (e.g. payroll.manage)
  * company-wide shifts General / Morning / Evening, assigned to employees
  * realistic attendance from 1 Oct until yesterday (late-but-complete days, half days, absences, a missed punch)
  * a few approved leaves, salary structures with bank details, and last month's payroll (paid)

    .venv/bin/python -m scripts.seed_hr_demo
"""
import random
import uuid
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from app import payroll_service
from app.db import SessionLocal
from app.models import (AttendanceEvent, Holiday, LeaveRequest, PayrollRun, Role, SalaryStructure, Shift, ShiftAssignment,
                        Staff, User)
from app.rbac import DEFAULT_ROLES

IST = ZoneInfo("Asia/Kolkata")
START = date(2026, 10, 1)
SHIFTS = [  # name, start, end, weekly offs
    ("General", "09:30", "18:30", [6]),
    ("Morning", "07:00", "16:00", [6]),
    ("Evening", "13:00", "22:00", [0]),
]
SHIFT_OF = {"vikram@hrms.test": "Morning", "rohan@hrms.test": "Morning", "pooja@hrms.test": "Evening"}
SALARY = {"HR Manager": 85000, "Operations Manager": 95000, "Branch Manager": 90000, "Executive": 28000,
          "Software Engineer": 75000, "Accountant": 40000, "Supervisor": 32000, "Sales Executive": 30000,
          "QA Engineer": 55000, "HR Executive": 30000}
BANKS = [("HDFC Bank", "HDFC"), ("ICICI Bank", "ICIC"), ("State Bank of India", "SBIN"), ("Axis Bank", "UTIB")]


def sync_roles(db) -> None:
    for r in DEFAULT_ROLES:
        row = db.get(Role, r["name"])
        if row:
            missing = [c for c in r["capabilities"] if c not in (row.capabilities or [])]
            if missing:
                row.capabilities = list(row.capabilities or []) + missing
    db.commit()


def ensure_shifts(db) -> dict:
    out = {}
    for name, a, b, offs in SHIFTS:
        s = db.query(Shift).filter(Shift.station_id.is_(None), Shift.name == name).first()
        if not s:
            s = Shift(station_id=None, name=name, start_time=a, end_time=b, grace_minutes=15, full_day_minutes=540,
                      half_day_minutes=270, weekly_offs=offs)
            db.add(s)
            db.flush()
        out[name] = s
    # the old per-branch "General" shifts are replaced by the company-wide one
    old = db.query(Shift).filter(Shift.station_id.isnot(None)).all()
    for o in old:
        db.query(AttendanceEvent).filter(AttendanceEvent.shift_id == o.id).update({"shift_id": out["General"].id})
        db.query(ShiftAssignment).filter(ShiftAssignment.shift_id == o.id).delete()
        db.query(Staff).filter(Staff.shift_id == o.id).update({"shift_id": out["General"].id})
        db.delete(o)
    db.commit()
    return out


def _hm(v):
    h, m = v.split(":")
    return time(int(h), int(m))


def backfill_attendance(db, shifts, keep_shifts: bool = False) -> int:
    """Demo punches from START until yesterday (replaces earlier demo punches; days with real punches are skipped).
    keep_shifts=True uses each person's current shift instead of re-assigning the demo shift pattern."""
    today = datetime.now(IST).date()
    holidays = {h.date for h in db.query(Holiday).all()}
    db.query(AttendanceEvent).filter(AttendanceEvent.device_id == "demo-seed").delete()
    db.commit()
    added = 0
    for s in db.query(Staff).order_by(Staff.employee_code).all():
        email = s.user.email if s.user else ""
        current = db.get(Shift, s.shift_id) if (keep_shifts and s.shift_id) else None
        sh = current or shifts[SHIFT_OF.get(email, "General")]
        s.shift_id = sh.id
        st = s.station
        lat, lon = st.geo_fence["center"] if st.geo_fence else (None, None)
        rng = random.Random(f"{s.employee_code}-attendance")
        on_leave = {d for l in db.query(LeaveRequest).filter(LeaveRequest.staff_id == s.id, LeaveRequest.status == "approved")
                    for d in (l.start_date + timedelta(days=i) for i in range((l.end_date - l.start_date).days + 1))}
        real_days = {e.captured_at_local.date() for e in db.query(AttendanceEvent).filter(AttendanceEvent.staff_id == s.id)}
        missed_once = False
        d = START
        while d < today:
            if d.weekday() in sh.weekly_offs or d in holidays or d in on_leave or d in real_days:
                d += timedelta(days=1)
                continue
            roll = rng.random()
            start = datetime.combine(d, _hm(sh.start_time))
            if roll < 0.04:                       # absent
                d += timedelta(days=1)
                continue
            if roll < 0.12:                       # came ~1 h late but completed 9 h -> still present
                tin = start + timedelta(minutes=rng.randint(45, 75))
                tout = tin + timedelta(minutes=rng.randint(545, 575))
            elif roll < 0.18:                     # half day
                tin = start + timedelta(minutes=rng.randint(-5, 10))
                tout = tin + timedelta(minutes=rng.randint(280, 320))
            else:                                 # normal day
                tin = start + timedelta(minutes=rng.randint(-20, 12))
                tout = tin + timedelta(minutes=rng.randint(545, 600))
            punches = [("in", tin), ("out", tout)]
            if not missed_once and d.month == 10 and d.day > 20 and rng.random() < 0.15:
                punches = [("in", tin)]           # forgot to punch out (shows as "missing punch")
                missed_once = True
            for ptype, local in punches:
                db.add(AttendanceEvent(
                    client_uuid=uuid.uuid4(), staff_id=s.id, station_id=s.station_id, device_id="demo-seed",
                    punch_type=ptype, capture_method="mobile", captured_at_local=local,
                    captured_at_utc=local.replace(tzinfo=IST).astimezone(timezone.utc),
                    gps_lat=(lat + 0.0003) if lat else None, gps_lon=(lon + 0.0002) if lon else None, gps_accuracy_m=12,
                    geo_fence_result=True, geo_distance_m=38, face_match_score=round(0.9 + rng.random() * 0.08, 3),
                    face_match_passed=True, shift_id=sh.id, status="accepted"))
                added += 1
            d += timedelta(days=1)
    db.commit()
    return added


def demo_leaves(db) -> None:
    def add(email, typ, a, b, reason):
        s = db.query(Staff).join(User, User.id == Staff.user_id).filter(User.email == email).first()
        if not s or db.query(LeaveRequest).filter(LeaveRequest.staff_id == s.id, LeaveRequest.start_date == a).first():
            return
        db.add(LeaveRequest(staff_id=s.id, station_id=s.station_id, leave_type=typ, start_date=a, end_date=b,
                            days=(b - a).days + 1, reason=reason, status="approved", approver_user_id=s.manager_user_id,
                            decided_by=s.manager_user_id, decided_at=datetime.now(timezone.utc), applied_via="app"))
    add("neha@hrms.test", "casual", date(2026, 10, 14), date(2026, 10, 15), "Family function")
    add("arjun@hrms.test", "unpaid", date(2026, 10, 27), date(2026, 10, 27), "Personal work")
    add("amit@hrms.test", "sick", date(2026, 11, 10), date(2026, 11, 11), "Fever")
    db.commit()


def salaries(db) -> int:
    n = 0
    for i, s in enumerate(db.query(Staff).order_by(Staff.employee_code).all()):
        if db.get(SalaryStructure, s.id):
            continue
        gross = SALARY.get((s.custom_fields or {}).get("designation"), 30000)
        bank, code = BANKS[i % len(BANKS)]
        db.add(SalaryStructure(staff_id=s.id, monthly_gross=gross, basic_pct=50, hra_pct_of_basic=50, pf_enabled=True,
                               professional_tax=200, bank_name=bank, account_number=f"50100{random.Random(i).randint(10**8, 10**9 - 1)}",
                               ifsc=f"{code}0{1000 + i * 37:06d}", account_holder=s.name, effective_from=date(2026, 4, 1)))
        n += 1
    db.commit()
    return n


def last_month_payroll(db) -> str | None:
    period = payroll_service.previous_period(datetime.now(IST).date())
    if db.query(PayrollRun).filter(PayrollRun.period == period).first():
        return None
    run = payroll_service.generate(db, period, "system")
    db.flush()
    from app.models import Payslip
    for i, slip in enumerate(db.query(Payslip).filter(Payslip.run_id == run.id).all()):
        if i % 3 != 2:
            slip.status, slip.employee_verified_at = "verified", datetime.now(timezone.utc)
    payroll_service.mark_paid(db, run, "system")
    db.commit()
    return period


def seed_feed(db) -> int:
    """Birthdays (one today, one tomorrow), an anniversary today, 30 days of event posts, an HR announcement."""
    from app import feed_service
    from app.models import FeedComment, FeedPost, FeedReaction, StaffFieldDef
    from sqlalchemy.orm.attributes import flag_modified

    if not db.get(StaffFieldDef, "date_of_birth"):
        db.add(StaffFieldDef(key="date_of_birth", label="Date of birth", field_type="date", sort_order=3))
    today = datetime.now(IST).date()
    plan = {  # email -> (birthday offset in days from today, birth year)
        "neha@hrms.test": (0, 1996), "amit@hrms.test": (1, 1994), "kiran@hrms.test": (5, 1997),
        "priya@hrms.test": (40, 1988), "hr@hrms.test": (40, 1988), "manager@hrms.test": (-20, 1987),
        "manager.mumbai@hrms.test": (60, 1990), "staff@hrms.test": (12, 1998), "vikram@hrms.test": (-3, 1992),
        "pooja@hrms.test": (90, 1999), "arjun@hrms.test": (150, 1995), "rohan@hrms.test": (200, 1993),
        "anjali@hrms.test": (250, 1997),
    }
    for st in db.query(Staff).all():
        email = st.user.email if st.user else ""
        cf = dict(st.custom_fields or {})
        if email in plan and not cf.get("date_of_birth"):
            off, year = plan[email]
            d = today + timedelta(days=off)
            cf["date_of_birth"] = date(year, d.month, min(d.day, 28) if d.month == 2 else d.day).isoformat()
        if email == "manager@hrms.test":      # work anniversary today
            cf["joining_date"] = date(today.year - 3, today.month, today.day).isoformat()
        if email == "anjali@hrms.test":       # anniversary in 3 days
            d = today + timedelta(days=3)
            cf["joining_date"] = date(today.year - 1, d.month, d.day).isoformat()
        st.custom_fields = cf
        flag_modified(st, "custom_fields")
    db.commit()

    n = 0
    for i in range(30, -1, -1):
        n += feed_service.generate_for_day(db, today - timedelta(days=i))
    db.commit()
    hr = db.query(User).filter(User.email == "hr@hrms.test").first()
    if hr and not db.query(FeedPost).filter(FeedPost.kind == "announcement").first():
        db.add(FeedPost(kind="announcement", event_date=today - timedelta(days=2), pinned=True, created_by=str(hr.id),
                        title="Welcome to the new Empvanta HRMS app! 📱",
                        body="Mark attendance with your face, apply leave, see your payslips and wish your colleagues "
                             "right here. Please upload your PAN, Aadhaar and education documents under Documents.",
                        created_at=datetime.now(timezone.utc) - timedelta(days=2)))
        db.add(FeedPost(kind="announcement", event_date=today - timedelta(days=6), created_by=str(hr.id),
                        title="Quarterly town hall on Friday",
                        body="All branches join on video at 4 PM this Friday. Agenda: results, new projects and Q&A.",
                        created_at=datetime.now(timezone.utc) - timedelta(days=6)))
        n += 2
    db.commit()
    # wishes on today's birthday post
    bday = db.query(FeedPost).filter(FeedPost.kind == "birthday", FeedPost.event_date == today).first()
    if bday and not db.query(FeedComment).filter(FeedComment.post_id == bday.id).first():
        for email, text, r in (("manager@hrms.test", "Happy birthday Neha! Have a great one 🎉", "celebrate"),
                               ("amit@hrms.test", "Many happy returns of the day! 🎂", "love"),
                               ("hr@hrms.test", "Happy birthday! Cake in the pantry at 4 😄", "celebrate")):
            u = db.query(User).filter(User.email == email).first()
            if u:
                db.add(FeedComment(post_id=bday.id, user_id=u.id, text=text))
                db.add(FeedReaction(post_id=bday.id, user_id=u.id, reaction=r))
        db.commit()
    return n


def main() -> None:
    with SessionLocal() as db:
        sync_roles(db)
        shifts = ensure_shifts(db)
        demo_leaves(db)
        n = backfill_attendance(db, shifts)
        k = salaries(db)
        p = last_month_payroll(db)
        f = seed_feed(db)
        print(f"feed: {f} posts added")
        print(f"roles synced; shifts {', '.join(shifts)}; {n} demo punches since {START}; {k} salary structures; "
              f"payroll {'generated + paid for ' + p if p else 'already present'}")


if __name__ == "__main__":
    main()

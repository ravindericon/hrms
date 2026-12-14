"""Idempotent seeding. Roles are inserted only if missing, so Super Admin edits survive restarts."""
import logging
import random
from datetime import date, timedelta

import numpy as np
from sqlalchemy.orm import Session

from app.models import Region, Role, RosterPolicy, Shift, Staff, StaffFieldDef, Station, User
from app.rbac import DEFAULT_ROLES, LEGACY_FUEL_STATION_ROLES
from app.security import hash_password

logger = logging.getLogger("hrms.seed")
DEMO_PASSWORD = "Admin@123"  # demo only (SEED_DEMO=true); never enable in production


def seed_roles(db: Session, include_legacy: bool = False) -> None:
    for r in DEFAULT_ROLES + (LEGACY_FUEL_STATION_ROLES if include_legacy else []):
        if not db.get(Role, r["name"]):
            db.add(Role(**r))
    db.commit()


def demo_embedding(seed: int, dims: int = 128) -> list[float]:
    return np.random.default_rng(seed).normal(size=dims).tolist()


# ---------------------------------------------------------------- generic demo company
# (branch code, name, region, address, lat, lon)
BRANCHES = [
    ("HQ-NOIDA", "Noida Head Office", "North", "Sector 63, Noida", 28.6200, 77.3800),
    ("BR-GGN", "Gurugram Branch", "North", "Cyber City, Gurugram", 28.4950, 77.0890),
    ("BR-MUM", "Mumbai Branch", "West", "Andheri East, Mumbai", 19.1136, 72.8697),
]
# (email, name, role, branch, department, designation, manager email)  - everyone is an employee with an app login
PEOPLE = [
    ("hr@hrms.test", "Priya Sharma", "hr_manager", "HQ-NOIDA", "HR", "HR Manager", None),
    ("manager@hrms.test", "Rahul Verma", "manager", "HQ-NOIDA", "Operations", "Operations Manager", "hr@hrms.test"),
    ("manager.mumbai@hrms.test", "Sneha Iyer", "manager", "BR-MUM", "Sales", "Branch Manager", "hr@hrms.test"),
    ("staff@hrms.test", "Demo Employee", "staff", "HQ-NOIDA", "Operations", "Executive", "manager@hrms.test"),
    ("amit@hrms.test", "Amit Kumar", "staff", "HQ-NOIDA", "Engineering", "Software Engineer", "manager@hrms.test"),
    ("neha@hrms.test", "Neha Gupta", "staff", "HQ-NOIDA", "Finance", "Accountant", "manager@hrms.test"),
    ("vikram@hrms.test", "Vikram Singh", "staff", "HQ-NOIDA", "Operations", "Supervisor", "manager@hrms.test"),
    ("pooja@hrms.test", "Pooja Mehta", "staff", "BR-GGN", "Sales", "Sales Executive", "manager@hrms.test"),
    ("arjun@hrms.test", "Arjun Nair", "staff", "BR-GGN", "Engineering", "QA Engineer", "manager@hrms.test"),
    ("kiran@hrms.test", "Kiran Patil", "staff", "BR-MUM", "Sales", "Sales Executive", "manager.mumbai@hrms.test"),
    ("rohan@hrms.test", "Rohan Desai", "staff", "BR-MUM", "Operations", "Executive", "manager.mumbai@hrms.test"),
    ("anjali@hrms.test", "Anjali Rao", "staff", "BR-MUM", "HR", "HR Executive", "manager.mumbai@hrms.test"),
]
DEPARTMENTS = ["Engineering", "Sales", "Operations", "Finance", "HR"]


def seed_demo(db: Session) -> None:
    """Generic HRMS demo company (only on an empty database). Every login uses DEMO_PASSWORD."""
    if db.query(Region).count():
        return
    from datetime import datetime, time, timezone
    from zoneinfo import ZoneInfo

    from app.models import AttendanceEvent, LeaveRequest
    import uuid as _uuid

    regions = {n: Region(code=n.upper(), name=f"{n} Region") for n in ("North", "West")}
    db.add_all(regions.values())
    db.flush()
    branches = {}
    for code, name, reg, addr, lat, lon in BRANCHES:
        branches[code] = Station(code=code, name=name, region_id=regions[reg].id, address=addr,
                                 geo_fence={"type": "circle", "center": [lat, lon], "radius_m": 200})
    db.add_all(branches.values())
    db.flush()
    for st in branches.values():
        db.add_all([Shift(station_id=st.id, name="General", start_time="09:30", end_time="18:30"),
                    RosterPolicy(station_id=st.id, name="Default", rotation_days=7, weekly_off_weekday=6)])
    db.add_all([StaffFieldDef(key="department", label="Department", field_type="select", options=DEPARTMENTS,
                              sort_order=1, show_in_list=True, required=False),
                StaffFieldDef(key="designation", label="Designation", field_type="text", sort_order=2, show_in_list=True),
                StaffFieldDef(key="joining_date", label="Joining date", field_type="date", sort_order=3),
                StaffFieldDef(key="blood_group", label="Blood group", field_type="select",
                              options=["A+", "A-", "B+", "B-", "O+", "O-", "AB+", "AB-"], sort_order=4)])
    pw = hash_password(DEMO_PASSWORD)
    db.add_all([User(email="superadmin@hrms.test", name="Super Admin", role="super_admin", password_hash=pw),
                User(email="admin@hrms.test", name="Admin", role="admin", password_hash=pw)])
    users, staff = {}, {}
    rng = random.Random(7)
    for n, (email, name, role, br, dept, desig, _mgr) in enumerate(PEOPLE, start=1):
        st = branches[br]
        u = User(email=email, name=name, role=role, password_hash=pw, scope_station_ids=[str(st.id)])
        db.add(u)
        db.flush()
        s = Staff(employee_code=f"EMP{n:03d}", name=name, contact_number=f"98{n:08d}", station_id=st.id, status="active",
                  enrolled_via="web", user_id=u.id,
                  custom_fields={"department": dept, "designation": desig,
                                 "joining_date": str(date(2022 + n % 4, 1 + n % 12, 1 + n % 27))})
        db.add(s)
        users[email], staff[email] = u, s
    db.flush()
    for email, *_rest, mgr in PEOPLE:
        if mgr:
            staff[email].manager_user_id = users[mgr].id

    # a week of past attendance for everyone except the demo login (so dashboards & reports aren't empty)
    ist = ZoneInfo("Asia/Kolkata")
    today = datetime.now(timezone.utc).astimezone(ist).date()
    day = today - timedelta(days=1)
    days = []
    while len(days) < 5:
        if day.weekday() < 5:
            days.append(day)
        day -= timedelta(days=1)
    for email, s in staff.items():
        if email == "staff@hrms.test":
            continue
        st = db.get(Station, s.station_id)
        lat, lon = st.geo_fence["center"]
        for d in days:
            for ptype, base in (("in", time(9, 20)), ("out", time(18, 25))):
                local = datetime.combine(d, base) + timedelta(minutes=rng.randint(-15, 25))
                db.add(AttendanceEvent(client_uuid=_uuid.uuid4(), staff_id=s.id, station_id=st.id, device_id="demo-seed",
                                       punch_type=ptype, capture_method="mobile", captured_at_local=local,
                                       captured_at_utc=local.replace(tzinfo=ist).astimezone(timezone.utc),
                                       gps_lat=lat + 0.0003, gps_lon=lon + 0.0002, gps_accuracy_m=12,
                                       geo_fence_result=True, geo_distance_m=40, face_match_score=0.9 + rng.random() * 0.08,
                                       face_match_passed=True, status="accepted"))
    # a couple of leave requests to show the approval flow
    nxt = today + timedelta(days=7)
    db.add_all([
        LeaveRequest(staff_id=staff["amit@hrms.test"].id, station_id=staff["amit@hrms.test"].station_id, leave_type="casual",
                     start_date=nxt, end_date=nxt + timedelta(days=1), days=2, reason="Family function",
                     approver_user_id=users["manager@hrms.test"].id, applied_via="app"),
        LeaveRequest(staff_id=staff["kiran@hrms.test"].id, station_id=staff["kiran@hrms.test"].station_id, leave_type="sick",
                     start_date=days[-1], end_date=days[-1], days=1, reason="Fever", status="approved",
                     approver_user_id=users["manager.mumbai@hrms.test"].id, decided_by=users["manager.mumbai@hrms.test"].id,
                     decided_at=datetime.now(timezone.utc), applied_via="app"),
    ])
    db.commit()
    logger.info("Demo company seeded (password %s)", DEMO_PASSWORD)

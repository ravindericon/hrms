"""Demo helper: create a user-app staff login at a station and (optionally) move that station's geo-fence.

    .venv/bin/python -m scripts.demo_staff                                  # staff@hrms.test at the first station
    .venv/bin/python -m scripts.demo_staff --lat 28.6139 --lon 77.2090 --radius 200   # put the fence where you are
    .venv/bin/python -m scripts.demo_staff --station NOIDA-01 --email ravi@hrms.test --name "Ravi Kumar"
    .venv/bin/python -m scripts.demo_staff --manager amo@hrms.test          # who approves this person's leave

The staff member is set ACTIVE directly (skips the KYC step - demo only) and has no face yet: the first login in
the app asks for face enrolment. --reset-face deletes an existing template so enrolment can be redone.
"""
import argparse

from app import biometric
from app.db import SessionLocal
from app.models import Staff, Station, User
from app.seed import seed_roles
from app.security import hash_password


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--station", help="station code (default: first station)")
    ap.add_argument("--email", default="staff@hrms.test")
    ap.add_argument("--password", default="Admin@123")
    ap.add_argument("--name", default="Demo Staff")
    ap.add_argument("--code", default="DEMO-001", help="employee code")
    ap.add_argument("--lat", type=float)
    ap.add_argument("--lon", type=float)
    ap.add_argument("--radius", type=float, default=200, help="fence radius in metres (with --lat/--lon)")
    ap.add_argument("--reset-face", action="store_true")
    ap.add_argument("--manager", default="manager@hrms.test", help="reporting manager login (approves leave); '' = none")
    a = ap.parse_args()

    with SessionLocal() as db:
        seed_roles(db)
        q = db.query(Station)
        st = q.filter(Station.code == a.station).first() if a.station else q.order_by(Station.code).first()
        if not st:
            raise SystemExit(f"Station not found: {a.station or '(none in DB)'}")
        if a.lat is not None and a.lon is not None:
            st.geo_fence = {"type": "circle", "center": [a.lat, a.lon], "radius_m": a.radius}

        staff = db.query(Staff).filter(Staff.employee_code == a.code).first()
        if staff is None:
            staff = Staff(employee_code=a.code, name=a.name, contact_number="9999999999", station_id=st.id,
                          enrolled_via="mobile_self_onboard")
            db.add(staff)
        staff.name, staff.station_id, staff.status = a.name, st.id, "active"
        db.flush()
        if a.reset_face:
            biometric.delete_template(db, staff)

        email = a.email.strip().lower()
        user = db.get(User, staff.user_id) if staff.user_id else db.query(User).filter(User.email == email).first()
        if user is None:
            user = User(email=email, name=a.name, password_hash="", role="staff")
            db.add(user)
        if user.role != "staff":
            raise SystemExit(f"{email} belongs to a non-staff login ({user.role}); pick another --email")
        user.email, user.name, user.status = email, a.name, "active"
        user.password_hash = hash_password(a.password)
        user.scope_station_ids = [str(st.id)]
        db.flush()
        staff.user_id = user.id
        mgr = db.query(User).filter(User.email == a.manager.strip().lower()).first() if a.manager else None
        if a.manager and not mgr:
            raise SystemExit(f"Manager login not found: {a.manager}")
        staff.manager_user_id = mgr.id if mgr else None
        db.commit()
        print(f"Staff   : {staff.name} ({staff.employee_code}) status={staff.status} face_enrolled={staff.has_face_template}")
        print(f"Station : {st.code} - {st.name}")
        print(f"Fence   : {st.geo_fence}")
        print(f"App login: {email} / {a.password}")
        print(f"Manager : {mgr.name + ' (' + mgr.email + ')' if mgr else '-'}")


if __name__ == "__main__":
    main()

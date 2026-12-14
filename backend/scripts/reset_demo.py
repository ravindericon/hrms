"""WIPE all business data and load the generic demo company (roles, branches, employees, managers, holidays).

    .venv/bin/python -m scripts.reset_demo --yes

Keeps: the schema, leave types. Back up first if the data matters:
    docker exec hrms_postgres pg_dump -U hrms -d hrms -Fc > backups/hrms_$(date +%F).dump
"""
import sys

from sqlalchemy import text

from app.db import SessionLocal, engine
from app.seed import DEMO_PASSWORD, seed_demo, seed_roles

TABLES = ("biometric.face_templates, attendance_events, audit_attendance_requests, notifications, shift_assignments, "
          "nozzle_allotments, roster_policies, shifts, leave_requests, regularization_requests, holidays, "
          "payslips, payroll_runs, salary_structures, muster_roll_entries, staff_documents, bulk_upload_batches, audit_logs, devices, system_settings, staff, users, "
          "stations, vendors, control_rooms, regions, staff_field_defs, roles")


def main() -> None:
    if "--yes" not in sys.argv:
        raise SystemExit("This deletes ALL data. Re-run with --yes to confirm.")
    with engine.begin() as c:
        c.execute(text(f"TRUNCATE {TABLES} CASCADE"))
    with SessionLocal() as db:
        seed_roles(db)
        seed_demo(db)
    from scripts.demo_holidays import main as holidays
    from scripts.seed_hr_demo import main as hr_demo
    holidays()
    hr_demo()
    print(f"Demo company loaded. Every login uses password {DEMO_PASSWORD}:")
    print("  superadmin@hrms.test, admin@hrms.test, hr@hrms.test (HR Manager)")
    print("  manager@hrms.test (Noida + Gurugram team), manager.mumbai@hrms.test (Mumbai team)")
    print("  staff@hrms.test (Demo Employee) + amit, neha, vikram, pooja, arjun, kiran, rohan, anjali @hrms.test")


if __name__ == "__main__":
    main()

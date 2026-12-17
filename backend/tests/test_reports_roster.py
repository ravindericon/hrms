import io
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from openpyxl import load_workbook

from app.db import SessionLocal
from app.models import (AttendanceEvent, LeaveRequest, NozzleAllotment, RosterPolicy, Shift, ShiftAssignment, StaffDocument)
from app.reports import REGISTRY
from tests.conftest import emb, kiosk_h, punch

TODAY = date.today()


def add_event(world, who, local_dt: datetime, ptype="in", method="kiosk", geo=None, status="accepted"):
    s = world.staff[who]
    with SessionLocal() as db:
        db.add(AttendanceEvent(client_uuid=uuid.uuid4(), staff_id=s.id, station_id=s.station_id, device_id="d", punch_type=ptype,
                               capture_method=method, captured_at_local=local_dt, captured_at_utc=local_dt.replace(tzinfo=timezone.utc) - timedelta(hours=5, minutes=30),
                               face_match_score=0.95, face_match_passed=True, geo_fence_result=geo, status=status))
        db.commit()


def at(d: date, h: int, m: int = 0) -> datetime:
    return datetime(d.year, d.month, d.day, h, m)


@pytest.fixture()
def data(world):
    """Two days of attendance for a1, one for a2/b1; leave, docs, assignments, nozzles."""
    d1, d2 = TODAY - timedelta(days=2), TODAY - timedelta(days=1)
    for d in (d1, d2):
        add_event(world, "a1", at(d, 6, 5), "in")
        add_event(world, "a1", at(d, 14, 0), "out")
    add_event(world, "a2", at(d1, 9), "in")
    add_event(world, "a2", at(d1, 17), "out")
    add_event(world, "b1", at(d1, 8), "in")
    add_event(world, "a1", at(d2, 20), "in", status="rejected")
    with SessionLocal() as db:
        morning = db.query(Shift).filter(Shift.station_id == world.s1.id, Shift.name == "Morning").one()
        for i in range(8):  # a1 on Morning for 8 consecutive days
            db.add(ShiftAssignment(staff_id=world.staff["a1"].id, shift_id=morning.id, station_id=world.s1.id, date=TODAY - timedelta(days=10 - i), generated_by="auto"))
        for i in range(4):
            db.add(NozzleAllotment(station_id=world.s1.id, staff_id=world.staff["a1"].id, nozzle_number="N3", shift_id=morning.id, date=TODAY - timedelta(days=6 - i)))
        db.add(LeaveRequest(staff_id=world.staff["a2"].id, station_id=world.s1.id, leave_type="casual", start_date=TODAY - timedelta(days=20),
                            end_date=TODAY + timedelta(days=2), status="approved"))
        db.add(LeaveRequest(staff_id=world.staff["a1"].id, station_id=world.s1.id, leave_type="outdoor_duty", start_date=d1, end_date=d2, status="approved"))
        db.add(LeaveRequest(staff_id=world.staff["b1"].id, station_id=world.s2.id, leave_type="sick", start_date=d1, end_date=d1, status="approved"))
        db.add(StaffDocument(staff_id=world.staff["a1"].id, doc_type="police_verification", status="pending", expiry_date=TODAY - timedelta(days=3)))
        db.commit()
    return world


def run(client, auth, email, key, **params):
    r = client.get(f"/api/reports/{key}", params=params, headers=auth(email))
    assert r.status_code == 200, r.text
    return r.json()


def col(rep, name):
    i = rep["columns"].index(name)
    return [r[i] for r in rep["rows"]]


def test_catalogue_has_all_twelve_reports(client, world, auth):
    keys = {r["key"] for r in client.get("/api/reports", headers=auth("central@t.io")).json()}
    assert keys == {"station_staff", "outdoor_duty", "leave", "long_leave", "shift_schedule", "blacklisting", "staff_productivity",
                    "document_tracking", "repetitive_shift", "repetitive_nozzle", "muster_roll", "daily_attendance"}


@pytest.mark.parametrize("key", sorted(REGISTRY))
def test_every_report_exports_to_xlsx_and_pdf(client, data, auth, key):
    h = auth("central@t.io")
    x = client.get(f"/api/reports/{key}", params={"format": "xlsx"}, headers=h)
    assert x.status_code == 200 and x.content[:2] == b"PK"
    wb = load_workbook(io.BytesIO(x.content))
    assert wb.active.max_row >= 3
    p = client.get(f"/api/reports/{key}", params={"format": "pdf"}, headers=h)
    assert p.status_code == 200 and p.content[:5] == b"%PDF-" and p.headers["content-type"] == "application/pdf"


def test_station_staff_report_numbers(client, data, auth):
    rep = run(client, auth, "op1@t.io", "station_staff", date_from=str(TODAY - timedelta(days=5)), date_to=str(TODAY))
    row = {r[3]: r for r in rep["rows"]}
    assert set(row) == {"A1", "A2"}                             # station-scoped; rejected punch ignored
    cols = rep["columns"]
    assert row["A1"][cols.index("Days Present")] == 2 and row["A1"][cols.index("Total Hours")] == 15.83  # 2 x 7h55m
    assert row["A2"][cols.index("Total Hours")] == 8.0


def test_reports_respect_scope(client, data, auth):
    for email, expected in [("op1@t.io", {"A1", "A2"}), ("amo@t.io", {"A1", "A2", "B1"}), ("vendor1@t.io", {"A1", "B1"}), ("op3@t.io", {"C1"})]:
        assert set(col(run(client, auth, email, "station_staff"), "Emp Code")) == expected
    assert client.get("/api/reports/station_staff", params={"station_id": str(world_id(data, "s3"))}, headers=auth("op1@t.io")).status_code == 403


def world_id(w, attr):
    return getattr(w, attr).id


def test_vendor_cannot_see_other_vendors_in_any_report(client, data, auth):
    for key in REGISTRY:
        rep = run(client, auth, "vendor1@t.io", key)
        flat = str(rep["rows"])
        assert "A2" not in flat and "C1" not in flat, key


def test_outdoor_duty(client, data, auth):
    rep = run(client, auth, "central@t.io", "outdoor_duty")
    assert len(rep["rows"]) == 1 and col(rep, "Duty Days") == [2] and col(rep, "Hours Logged") == [15.83]


def test_leave_reconciliation_flags_conflict(client, data, auth):
    rep = run(client, auth, "central@t.io", "leave")
    verdict = {r[0]: r[-1] for r in rep["rows"] if r[2] == "casual"}
    assert verdict["A2"].startswith("CONFLICT")            # a2 punched on d1 while on approved leave
    assert rep["summary"]["Conflicts"] >= 1


def test_long_leave(client, data, auth):
    with SessionLocal() as db:
        from app.models import Staff
        db.get(Staff, data.staff["c1"].id).created_at = datetime.now(timezone.utc) - timedelta(days=30)  # old hire, never punched
        db.commit()
    rep = run(client, auth, "central@t.io", "long_leave")
    basis = {(r[0], r[2]) for r in rep["rows"]}
    assert ("A2", "Approved leave") in basis
    assert ("C1", "No punches (unexplained)") in basis     # never punched
    assert ("A1", "No punches (unexplained)") not in basis


def test_document_tracking_flags(client, data, auth):
    rep = run(client, auth, "central@t.io", "document_tracking")
    flags = {(r[0], r[2]): r[-1] for r in rep["rows"]}
    assert flags[("A1", "police_verification")] == "EXPIRED"
    assert rep["summary"]["Expired"] >= 1


def test_repetitive_reports(client, data, auth):
    rep = run(client, auth, "central@t.io", "repetitive_shift", date_from=str(TODAY - timedelta(days=30)))
    assert col(rep, "Emp Code") == ["A1"] and col(rep, "Consecutive Days") == [8]
    nz = run(client, auth, "central@t.io", "repetitive_nozzle", date_from=str(TODAY - timedelta(days=30)))
    assert col(nz, "Nozzle") == ["N3"] and col(nz, "Consecutive Days") == [4]


def test_productivity(client, data, auth):
    rep = run(client, auth, "op1@t.io", "staff_productivity")
    r = {x[0]: x for x in rep["rows"]}
    assert r["A1"][rep["columns"].index("Rejected Punches")] == 1


def test_blacklisting_report(client, data, auth):
    sid = data.staff["a1"].id
    client.post(f"/api/staff/{sid}/blacklist", json={"reason": "Theft of fuel"}, headers=auth("amo@t.io"))
    client.post(f"/api/staff/{sid}/whitelist", json={"reason": "Cleared by inquiry"}, headers=auth("amo@t.io"))
    rep = run(client, auth, "central@t.io", "blacklisting")
    assert {r[4] for r in rep["rows"]} == {"Blacklisted", "Whitelisted"} and "Theft of fuel" in str(rep["rows"])
    assert run(client, auth, "op3@t.io", "blacklisting")["rows"] == []


def test_muster_roll_and_persist(client, data, auth):
    period = TODAY.strftime("%Y-%m")
    if TODAY.day < 4:
        pytest.skip("needs a few days elapsed in the month")
    rep = run(client, auth, "op1@t.io", "muster_roll", period=period)
    cols = rep["columns"]
    row = {r[1]: r for r in rep["rows"]}
    assert row["A1"][cols.index("Days Present")] == 2
    assert row["A2"][cols.index("Days Present")] == 1 and row["A2"][cols.index("Days On Leave")] >= 1
    assert client.post("/api/reports/muster_roll/generate", params={"period": period}, headers=auth("op1@t.io")).status_code == 403
    r = client.post("/api/reports/muster_roll/generate", params={"period": period}, headers=auth("amo@t.io"))
    assert r.status_code == 200 and r.json()["entries"] == 3                       # AMO region: a1, a2, b1
    assert client.post("/api/reports/muster_roll/generate", params={"period": period}, headers=auth("amo@t.io")).status_code == 200  # idempotent
    from app.models import MusterRollEntry
    with SessionLocal() as db:
        assert db.query(MusterRollEntry).count() == 3


def test_report_validation(client, world, auth):
    h = auth("central@t.io")
    assert client.get("/api/reports/nope", headers=h).status_code == 404
    assert client.get("/api/reports/muster_roll", params={"period": "2026-13"}, headers=h).status_code == 422
    assert client.get("/api/reports/leave", params={"format": "docx"}, headers=h).status_code == 422
    assert client.get("/api/reports/leave", params={"date_from": "2026-01-01", "date_to": "2025-01-01"}, headers=h).status_code == 422


def test_new_report_is_just_a_function(client, world, auth):
    from app.reports import ReportResult, report

    @report("custom_x", "Custom X", "test", [])
    def custom(c):
        return ReportResult(["k"], [[1], [2]], {"n": 2})
    try:
        rep = run(client, auth, "central@t.io", "custom_x")
        assert rep["rows"] == [[1], [2]]
        assert client.get("/api/reports/custom_x", params={"format": "pdf"}, headers=auth("central@t.io")).content[:4] == b"%PDF"
    finally:
        REGISTRY.pop("custom_x")


# ---------------------------------------------------------------- shifts / roster
def test_shift_crud_and_validation(client, world, auth):
    h = auth("op1@t.io")
    base = {"station_id": str(world.s1.id), "name": "Eve", "start_time": "16:00", "end_time": "23:00"}
    assert client.post("/api/shifts", json=base, headers=h).status_code == 201
    assert client.post("/api/shifts", json={**base, "start_time": "25:00"}, headers=h).status_code == 422
    assert client.post("/api/shifts", json={**base, "station_id": str(world.s3.id)}, headers=h).status_code == 404
    assert {s["name"] for s in client.get("/api/shifts", headers=h).json()} == {"Morning", "Night", "Eve"}


def test_roster_generation_rotation_manual_override_and_leave(client, world, auth):
    h = auth("central@t.io")
    start = date(2026, 3, 2)  # Monday
    assert client.put("/api/roster-policies", json={"station_id": str(world.s1.id), "rotation_days": 3, "weekly_off_weekday": 6}, headers=h).status_code == 200
    # manual override must survive regeneration; approved leave is skipped
    morning = next(s for s in client.get("/api/shifts", headers=h).json() if s["name"] == "Morning" and s["station_id"] == str(world.s1.id))
    a1 = str(world.staff["a1"].id)
    assert client.post("/api/assignments", json={"staff_id": a1, "shift_id": morning["id"], "date": "2026-03-03"}, headers=h).status_code == 201
    with SessionLocal() as db:
        db.add(LeaveRequest(staff_id=world.staff["a2"].id, station_id=world.s1.id, leave_type="casual", start_date=date(2026, 3, 4),
                            end_date=date(2026, 3, 4), status="approved"))
        db.commit()
    res = client.post("/api/roster/generate", json={"station_id": str(world.s1.id), "start": str(start), "end": str(start + timedelta(days=13))}, headers=h)
    assert res.status_code == 200
    again = client.post("/api/roster/generate", json={"station_id": str(world.s1.id), "start": str(start), "end": str(start + timedelta(days=13))}, headers=h)
    assert again.json()["created"] == res.json()["created"]       # regenerate is idempotent
    rows = client.get("/api/assignments", params={"station_id": str(world.s1.id), "date_from": str(start), "date_to": str(start + timedelta(days=13))}, headers=h).json()
    by = {(r["employee_code"], r["date"]): r for r in rows}
    assert by[("A1", "2026-03-03")]["generated_by"] == "manual" and by[("A1", "2026-03-03")]["shift_name"] == "Morning"
    assert ("A2", "2026-03-04") not in by                          # on leave
    assert not any(r["date"] in ("2026-03-08", "2026-03-15") for r in rows)  # Sundays off
    a1_shifts = [by[("A1", str(start + timedelta(days=i)))]["shift_name"] for i in range(14) if ("A1", str(start + timedelta(days=i))) in by]
    assert len(set(a1_shifts)) > 1                                 # rotates
    assert client.post("/api/roster/generate", json={"station_id": str(world.s1.id), "start": str(start), "end": "2020-01-01"}, headers=h).status_code == 422


def test_roster_permissions(client, world, auth):
    body = {"station_id": str(world.s1.id), "start": "2026-03-02", "end": "2026-03-04"}
    assert client.post("/api/roster/generate", json=body, headers=auth("op1@t.io")).status_code == 403
    assert client.post("/api/roster/generate", json={**body, "station_id": str(world.s3.id)}, headers=auth("admin@t.io")).status_code == 422  # no shifts at S3


def test_unassign_and_wrong_shift(client, world, auth):
    h = auth("op1@t.io")
    other = client.post("/api/shifts", json={"station_id": str(world.s1.id), "name": "X", "start_time": "01:00", "end_time": "02:00"}, headers=h).json()
    with SessionLocal() as db:
        from app.models import Station
        sh3 = Shift(station_id=world.s3.id, name="S3 shift", start_time="06:00", end_time="14:00")
        db.add(sh3)
        db.commit()
        sh3_id = str(sh3.id)
    assert client.post("/api/assignments", json={"staff_id": str(world.staff["a1"].id), "shift_id": sh3_id, "date": "2026-03-03"}, headers=h).status_code == 422
    a = client.post("/api/assignments", json={"staff_id": str(world.staff["a1"].id), "shift_id": other["id"], "date": "2026-03-03"}, headers=h).json()
    assert client.delete(f"/api/assignments/{a['id']}", headers=h).status_code == 200


# ---------------------------------------------------------------- leave + dashboard
def test_leave_flow(client, world, auth):
    h = auth("op1@t.io")
    body = {"staff_id": str(world.staff["a1"].id), "leave_type": "casual", "start_date": "2026-04-01", "end_date": "2026-04-03"}
    lv = client.post("/api/leave", json=body, headers=h).json()
    assert client.post("/api/leave", json=body, headers=h).status_code == 409                         # overlap
    assert client.post("/api/leave", json={**body, "end_date": "2026-03-01"}, headers=h).status_code == 422
    assert client.post(f"/api/leave/{lv['id']}/decide", json={"status": "rejected"}, headers=h).status_code == 422
    assert client.post(f"/api/leave/{lv['id']}/decide", json={"status": "approved"}, headers=h).json()["status"] == "approved"
    assert client.post(f"/api/leave/{lv['id']}/decide", json={"status": "approved"}, headers=h).status_code == 409
    assert client.post(f"/api/leave/{lv['id']}/reconcile", headers=h).json()["reconciled"]
    assert client.get("/api/leave", headers=auth("op3@t.io")).json() == []
    assert len(client.get("/api/leave", headers=auth("vendor1@t.io")).json()) == 1


def test_dashboard_summary_and_live(client, world, auth):
    client.post("/api/attendance", json=punch(world, "a1"), headers=kiosk_h(world))
    client.post("/api/attendance", json=punch(world, "a1", embedding=emb(99)), headers=kiosk_h(world))
    s = client.get("/api/dashboard/summary", headers=auth("op1@t.io")).json()
    assert s["total_staff"] == 2 and s["present_last_24h"] == 1 and s["punches_last_24h"] == 1 and s["rejected_last_24h"] == 1
    live = client.get("/api/dashboard/live", headers=auth("op1@t.io")).json()
    assert len(live) == 2 and live[0]["staff_name"] == "a1"
    assert client.get("/api/dashboard/live", headers=auth("op3@t.io")).json() == []

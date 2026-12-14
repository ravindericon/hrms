"""Shift-based attendance rules, the month calendar, payroll calculation/schedule and employee documents."""
import json
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app import payroll_service
from app.attendance_rules import month_calendar
from app.db import SessionLocal
from app.models import AttendanceEvent, PayrollRun, SalaryStructure, Shift, Staff
from tests.test_leave_manager import _staff_login

IST = ZoneInfo("Asia/Kolkata")


def _punch(db, staff, local: datetime, ptype: str):
    import uuid
    db.add(AttendanceEvent(client_uuid=uuid.uuid4(), staff_id=staff.id, station_id=staff.station_id, device_id="t",
                           punch_type=ptype, capture_method="mobile", captured_at_local=local,
                           captured_at_utc=local.replace(tzinfo=IST).astimezone(timezone.utc), face_match_score=0.9,
                           face_match_passed=True, status="accepted"))


def _prev_month():
    t = datetime.now(IST).date()
    p = date(t.year, t.month, 1) - timedelta(days=1)
    return p.year, p.month


def test_rules_late_but_complete_is_present_half_day_absent_missing(world):
    y, m = _prev_month()
    with SessionLocal() as db:
        sh = Shift(station_id=None, name="Gen", start_time="09:30", end_time="18:30", weekly_offs=[6])
        db.add(sh)
        db.flush()
        s = db.get(Staff, world.staff["a1"].id)
        s.shift_id = sh.id
        days = [d for d in (date(y, m, i) for i in range(1, 29)) if d.weekday() != 6][:5]
        at = lambda d, h, mi: datetime(d.year, d.month, d.day, h, mi)  # noqa: E731
        _punch(db, s, at(days[0], 9, 25), "in"); _punch(db, s, at(days[0], 18, 40), "out")    # on time, 9h15
        _punch(db, s, at(days[1], 10, 35), "in"); _punch(db, s, at(days[1], 19, 40), "out")   # 1h late, 9h05 -> present
        _punch(db, s, at(days[2], 9, 30), "in"); _punch(db, s, at(days[2], 14, 30), "out")    # 5h -> half day
        _punch(db, s, at(days[3], 9, 30), "in"); _punch(db, s, at(days[3], 11, 0), "out")    # 1.5h -> absent
        _punch(db, s, at(days[4], 9, 30), "in")                                                # no OUT -> missing
        db.commit()
        cal = {d["date"]: d for d in month_calendar(db, s, y, m)["days"]}
    st = [cal[d.isoformat()]["status"] for d in days]
    assert st == ["present", "present", "half_day", "absent", "missing_punch"]
    assert cal[days[1].isoformat()]["late_by_minutes"] == 50
    assert cal[days[2].isoformat()]["lop"] == 0.5 and cal[days[4].isoformat()]["can_regularize"] in (True, False)
    sunday = next(d for d in (date(y, m, i) for i in range(1, 29)) if d.weekday() == 6)
    assert cal[sunday.isoformat()]["status"] == "weekly_off"


def test_payroll_prorates_by_loss_of_pay_and_employee_verifies(client, world, auth):
    y, m = _prev_month()
    period = f"{y:04d}-{m:02d}"
    me = _staff_login(client, world, auth)
    admin = auth("admin@t.io")
    sid = world.staff["a1"].id
    r = client.put(f"/api/staff/{sid}/salary", headers=admin, json={"monthly_gross": 31000, "bank_name": "HDFC Bank",
                                                                    "account_number": "50100123456789", "ifsc": "HDFC0001234"})
    assert r.status_code == 200 and r.json()["breakup"] == {"basic": 15500, "hra": 7750, "special": 7750}
    assert client.put(f"/api/staff/{sid}/salary", headers=admin, json={"monthly_gross": 1, "ifsc": "bad"}).status_code == 422
    # no punches at all last month -> every working day is loss of pay
    run = client.post("/api/payroll/runs", headers=admin, json={"period": period}).json()
    assert run["totals"]["employees"] == 1
    assert client.post("/api/payroll/runs", headers=admin, json={"period": period}).status_code == 409
    cur = datetime.now(IST).date()
    assert client.post("/api/payroll/runs", headers=admin, json={"period": f"{cur.year:04d}-{cur.month:02d}"}).status_code == 422

    mine = client.get("/api/me/payslips", headers=me).json()
    slip = mine["to_verify"][0]
    with SessionLocal() as db:
        s = db.get(Staff, sid)
        cal = month_calendar(db, s, y, m)
    assert slip["lop_days"] == cal["summary"]["lop_days"] and slip["paid_days"] == cal["summary"]["paid_days"]
    assert slip["bank"]["account"] == "XXXXXX6789"
    expected_basic = round(15500 * slip["paid_days"] / slip["days_in_month"])
    assert slip["earnings"][0]["amount"] == expected_basic
    assert client.get(f"/api/payslips/{slip['id']}/pdf", headers=me).content[:4] == b"%PDF"
    assert client.get(f"/api/payslips/{slip['id']}/pdf", headers=auth("op3@t.io")).status_code == 404

    q = client.post(f"/api/me/payslips/{slip['id']}/query", headers=me, json={"text": "My leave was approved"}).json()
    assert q["status"] == "query"
    paid = client.post(f"/api/payroll/runs/{period}/mark-paid", headers=admin).json()
    assert paid["totals"]["on_hold"] == 1                          # the queried slip is held
    rep = client.post(f"/api/payroll/payslips/{slip['id']}/reply", headers=admin, json={"reply": "Corrected"}).json()
    assert rep["status"] == "paid" and rep["query_reply"] == "Corrected"


def test_scheduler_generates_on_the_first_and_credits_on_the_credit_day(world):
    with SessionLocal() as db:
        db.add(SalaryStructure(staff_id=world.staff["a1"].id, monthly_gross=20000))
        db.commit()
        out = payroll_service.scheduled_tick(db, datetime(2030, 3, 1, 8, 0, tzinfo=IST))
        assert out["payroll_generated"] is None                       # before 09:00
        out = payroll_service.scheduled_tick(db, datetime(2030, 3, 1, 9, 5, tzinfo=IST))
        assert out["payroll_generated"] == "2030-02"
        out = payroll_service.scheduled_tick(db, datetime(2030, 3, 6, 10, 0, tzinfo=IST))
        assert out["payroll_reminders"] == 1                          # day before credit, slip not verified
        out = payroll_service.scheduled_tick(db, datetime(2030, 3, 7, 9, 30, tzinfo=IST))
        assert out["payroll_paid"] == "2030-02"
        assert db.query(PayrollRun).filter(PayrollRun.period == "2030-02").one().status == "paid"


def test_shift_crud_and_assignment(client, world, auth):
    admin = auth("admin@t.io")
    body = {"name": "Night", "start_time": "22:00", "end_time": "07:00", "grace_minutes": 10, "full_day_minutes": 480,
            "half_day_minutes": 240, "weekly_offs": [5, 6]}
    sh = client.post("/api/shifts", headers=admin, json=body).json()
    assert sh["station_id"] is None and sh["weekly_offs"] == [5, 6]
    assert client.post("/api/shifts", headers=admin, json={**body, "half_day_minutes": 500}).status_code == 422
    assert client.post("/api/shifts", headers=auth("op1@t.io"), json=body).status_code == 403   # company-wide needs global
    ids = [str(world.staff["a1"].id), str(world.staff["a2"].id)]
    assert client.put("/api/shifts/assign", headers=admin, json={"staff_ids": ids, "shift_id": sh["id"]}).json()["changed"] == 2
    assert [x for x in client.get("/api/shifts", headers=admin).json() if x["id"] == sh["id"]][0]["members"] == 2
    cal = client.get(f"/api/staff/{ids[0]}/calendar", headers=admin, params={"month": "2030-01"}).json()
    assert cal["shift"]["name"] == "Night" and len(cal["days"]) == 31


def test_documents_upload_validation_and_access(client, world, auth):
    me = _staff_login(client, world, auth)
    pdf = ("scan.pdf", b"%PDF-1.4 test", "application/pdf")
    post = lambda data, f=pdf: client.post("/api/me/documents", headers=me, data=data, files={"file": f} if f else None)  # noqa: E731
    assert post({"doc_type": "pan", "doc_number": "BAD1"}).status_code == 422
    assert post({"doc_type": "pan", "doc_number": "abcde1234f"}).json()["doc_number"] == "ABCDE1234F"
    assert post({"doc_type": "pan", "doc_number": "ABCDE1234F"}).status_code == 409
    assert post({"doc_type": "aadhaar", "doc_number": "234567890123"}).status_code == 409   # fixture has a verified one
    assert post({"doc_type": "passport", "doc_number": "a1234567"}).json()["doc_number"] == "A1234567"
    assert post({"doc_type": "uan", "doc_number": "100200300400"}, None).status_code == 201
    assert post({"doc_type": "class10"}, None).status_code == 422                         # file required
    assert post({"doc_type": "class10"}, ("x.pdf", b"<html>", "application/pdf")).status_code == 422  # not a real PDF
    for deg in ("B.Tech", "M.Tech"):
        assert post({"doc_type": "degree", "details": json.dumps({"degree": deg, "year": "2020"})}).status_code == 201
    docs = client.get("/api/me/documents", headers=me).json()["documents"]
    assert len(docs) == 6 and {"XXXX XXXX 0123", None} >= {x["doc_number"] for x in docs if x["doc_type"] == "aadhaar"}
    d = docs[0]
    assert client.get(f"/api/documents/{d['id']}/file", headers=me).content.startswith(b"%PDF")
    assert client.get(f"/api/documents/{d['id']}/file", headers=auth("op3@t.io")).status_code == 404
    hr = auth("op1@t.io")
    assert client.post(f"/api/staff/{world.staff['a1'].id}/documents/upload", headers=hr,
                       data={"doc_type": "class12"}, files={"file": pdf}).json()["uploaded_via"] == "dashboard"

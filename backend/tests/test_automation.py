"""Roster grid + nozzle rotation, nightly automation (roster / muster / compliance), outdoor-duty punches, daily report."""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app import automation_service
from app.db import SessionLocal
from app.models import ComplianceAlert, JobRun, LeaveRequest, MusterRollEntry, NozzleAllotment, Staff, StaffDocument
from tests.conftest import mobile_h, punch

IST = ZoneInfo("Asia/Kolkata")
OUTSIDE = {"gps_lat": 28.70, "gps_lon": 77.10, "gps_accuracy_m": 10}


def _policy(client, h, world, **kw):
    body = {"station_id": str(world.s1.id), "rotation_days": 7, "max_consecutive_same_nozzle": 2, "nozzle_count": 4, **kw}
    r = client.put("/api/roster-policies", json=body, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def test_nozzle_rotation_respects_max_consecutive_days(client, world, auth):
    h = auth("admin@t.io")
    pol = _policy(client, h, world)
    assert pol["nozzle_count"] == 4 and pol["auto_generate"] is False
    start = date.today() + timedelta(days=1)
    res = client.post("/api/roster/generate", json={"station_id": str(world.s1.id), "start": str(start),
                                                    "end": str(start + timedelta(days=13))}, headers=h).json()
    assert res["nozzles_allotted"] == res["created"] > 0  # 2 staff, 4 nozzles: everyone on duty gets one
    with SessionLocal() as db:
        rows = db.query(NozzleAllotment).filter(NozzleAllotment.station_id == world.s1.id).order_by(NozzleAllotment.date).all()
        by_staff: dict = {}
        for n in rows:
            by_staff.setdefault(n.staff_id, []).append(n.nozzle_number)
            assert n.generated_by == "auto"
    for seq in by_staff.values():  # never more than 2 days in a row on the same nozzle
        run = best = 1
        for a, b in zip(seq, seq[1:]):
            run = run + 1 if a == b else 1
            best = max(best, run)
        assert best <= 2


def test_roster_grid_and_manual_nozzle_override(client, world, auth):
    h = auth("admin@t.io")
    _policy(client, h, world)
    start = date.today() + timedelta(days=1)
    end = start + timedelta(days=6)
    client.post("/api/roster/generate", json={"station_id": str(world.s1.id), "start": str(start), "end": str(end)}, headers=h)
    g = client.get("/api/roster/grid", params={"station_id": str(world.s1.id), "start": str(start), "end": str(end)},
                   headers=h).json()
    assert len(g["dates"]) == 7 and {s["name"] for s in g["staff"]} == {"a1", "a2"}
    a1 = world.staff["a1"]
    cell = g["cells"][f"{a1.id}|{start}"]
    assert cell["shift"]["generated_by"] == "auto" and cell["nozzle"]["number"]
    # manual nozzle replaces the auto one and survives regeneration
    r = client.post("/api/nozzles", json={"staff_id": str(a1.id), "shift_id": cell["shift"]["shift_id"], "nozzle_number": "9",
                                          "date": str(start)}, headers=h)
    assert r.status_code == 201
    client.post("/api/roster/generate", json={"station_id": str(world.s1.id), "start": str(start), "end": str(end)}, headers=h)
    g = client.get("/api/roster/grid", params={"station_id": str(world.s1.id), "start": str(start), "end": str(end)},
                   headers=h).json()
    assert g["cells"][f"{a1.id}|{start}"]["nozzle"] == {**g["cells"][f"{a1.id}|{start}"]["nozzle"], "number": "9",
                                                         "generated_by": "manual"}
    assert client.delete(f"/api/nozzles/{g['cells'][f'{a1.id}|{start}']['nozzle']['id']}", headers=h).status_code == 200


def test_automation_tick_runs_each_job_once_a_day(client, world, auth, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "seed_demo", False)  # production: no demo top-up job
    h = auth("admin@t.io")
    _policy(client, h, world, auto_generate=True, horizon_days=5)
    now = datetime.now(IST).replace(hour=2, minute=0)
    with SessionLocal() as db:
        out = automation_service.tick(db, now)
        assert set(out) == {"roster", "muster", "compliance"}
        assert out["roster"]["branches"] == 1 and out["roster"]["assignments"] > 0
        assert out["muster"]["rows"] >= 1 and db.query(MusterRollEntry).count() >= 1
        assert db.get(JobRun, "roster").last_run_on == now.date()
        assert automation_service.tick(db, now) == {}  # already ran today
        assert automation_service.tick(db, now.replace(hour=0)) == {}  # before automation_hour on a new day too
    st = client.get("/api/automation/status", headers=h).json()
    assert {j["name"] for j in st} == {"roster", "muster", "compliance"} and all(j["last_run_on"] for j in st)
    assert client.post("/api/automation/compliance/run", headers=h).status_code == 200


def test_compliance_alerts_raise_resolve_and_clear(client, world, auth):
    h = auth("admin@t.io")
    a1 = world.staff["a1"]
    with SessionLocal() as db:
        db.add(StaffDocument(staff_id=a1.id, doc_type="passport", status="verified", expiry_date=date.today() - timedelta(days=1)))
        db.add(StaffDocument(staff_id=a1.id, doc_type="pan", status="verified", expiry_date=date.today() + timedelta(days=10)))
        pend = Staff(employee_code="P1", name="Pending Joiner", contact_number="9000000000", station_id=world.s1.id,
                     status="pending_kyc", created_at=datetime.now(timezone.utc) - timedelta(days=9))
        db.add(pend)
        db.commit()
    assert client.post("/api/automation/compliance/run", headers=h).json()["result"]["raised"] >= 3
    alerts = client.get("/api/compliance/alerts", headers=h).json()
    kinds = {a["kind"] for a in alerts["items"]}
    assert {"doc_expired", "doc_expiring", "kyc_pending"} <= kinds
    assert alerts["counts"]["doc_expired"] == 1
    # station operators only see their branch; S3 operator sees none of S1's alerts
    seen_by_op3 = client.get("/api/compliance/alerts", headers=auth("op3@t.io")).json()["items"]
    assert seen_by_op3 and all(a["station_name"] == "Station 3" for a in seen_by_op3)
    exp = next(a for a in alerts["items"] if a["kind"] == "doc_expired")
    assert client.post(f"/api/compliance/alerts/{exp['id']}/resolve", json={"note": "Renewal submitted"}, headers=h).status_code == 200
    # the joiner gets activated -> the kyc alert clears on the next run; the resolved alert stays resolved
    with SessionLocal() as db:
        db.query(Staff).filter(Staff.employee_code == "P1").update({"status": "inactive"})
        db.commit()
    client.post("/api/automation/compliance/run", headers=h)
    with SessionLocal() as db:
        kyc = db.query(ComplianceAlert).filter(ComplianceAlert.kind == "kyc_pending").one()
        assert kyc.status == "cleared" and kyc.resolved_by == "system"
        assert db.query(ComplianceAlert).filter(ComplianceAlert.kind == "doc_expired").one().status == "resolved"


def test_outdoor_duty_allows_punch_away_from_branch(client, world):
    r = client.post("/api/attendance", json=punch(world, method="mobile", **OUTSIDE), headers=mobile_h(world)).json()
    assert r["reject_reason"] == "outside_geofence"
    with SessionLocal() as db:
        db.add(LeaveRequest(staff_id=world.staff["a1"].id, station_id=world.s1.id, leave_type="outdoor_duty", status="approved",
                            start_date=date.today() - timedelta(days=1), end_date=date.today() + timedelta(days=1),
                            reason="Client visit"))
        db.commit()
    r = client.post("/api/attendance", json=punch(world, method="mobile", **OUTSIDE), headers=mobile_h(world)).json()
    assert r["status"] == "accepted" and r["outdoor_duty"] is True and r["geo_fence_result"] is False
    # poor GPS is still refused even on outdoor duty
    r = client.post("/api/attendance", json=punch(world, method="mobile", ptype="out", gps_lat=28.7, gps_lon=77.1,
                                                  gps_accuracy_m=900), headers=mobile_h(world)).json()
    assert r["reject_reason"] == "gps_accuracy_poor"


def test_daily_attendance_report(client, world, auth):
    h = auth("admin@t.io")
    cat = client.get("/api/reports", headers=h).json()
    assert len(cat) >= 12 and any(r["key"] == "daily_attendance" for r in cat)
    r = client.get("/api/reports/daily_attendance", params={"station_id": str(world.s1.id),
                                                            "date_from": str(date.today() - timedelta(days=6)),
                                                            "date_to": str(date.today())}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["columns"][:4] == ["Date", "Station", "Emp Code", "Name"] and "Late arrivals" in body["summary"]
    assert client.get("/api/reports/daily_attendance", params={"format": "xlsx"}, headers=h).status_code == 200


def test_demo_top_up_only_on_demo_deployments(client, world, monkeypatch):
    from app.config import settings
    from app.models import AttendanceEvent
    monkeypatch.setattr(settings, "seed_demo", False)
    assert "demo_data" not in automation_service.jobs()
    monkeypatch.setattr(settings, "seed_demo", True)
    assert automation_service.jobs()[0] == "demo_data"
    # a real punch today is kept; demo punches fill earlier days only
    real = client.post("/api/attendance", json=punch(world, method="mobile", gps_lat=28.62, gps_lon=77.38, gps_accuracy_m=10),
                       headers=mobile_h(world)).json()
    with SessionLocal() as db:
        res = automation_service.run_job(db, "demo_data")
        assert res["demo_punches"] > 0
        assert db.get(AttendanceEvent, real["event_id"]) is not None
        demo_days = {e.captured_at_local.date() for e in db.query(AttendanceEvent).filter(AttendanceEvent.device_id == "demo-seed")}
        assert demo_days and max(demo_days) < datetime.now(IST).date()

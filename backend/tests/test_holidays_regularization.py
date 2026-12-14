"""Holiday calendar (and its effect on leave days) + attendance regularization."""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from tests.conftest import punch
from tests.test_leave_manager import _set_manager, _staff_login

IST = ZoneInfo("Asia/Kolkata")
TODAY = datetime.now(timezone.utc).astimezone(IST).date()
D = lambda n: (TODAY + timedelta(days=n)).isoformat()  # noqa: E731


def test_holidays_excluded_from_leave_days(client, world, auth):
    admin = auth("admin@t.io")
    h = client.post("/api/holidays", json={"date": D(10), "name": "Test Festival", "kind": "festival"}, headers=admin)
    assert h.status_code == 201
    assert client.post("/api/holidays", json={"date": D(10), "name": "Dup"}, headers=admin).status_code == 409
    assert client.post("/api/holidays", json={"date": D(11), "name": "X"}, headers=auth("op1@t.io")).status_code == 403
    # region-specific holiday for the other region does not apply to a1 (station S1 is in ZA)
    client.post("/api/holidays", json={"date": D(11), "name": "ZB only", "region_id": str(world.region_b.id)}, headers=admin)

    me = _staff_login(client, world, auth)
    names = [x["name"] for x in client.get("/api/me/holidays", headers=me).json()]
    assert "Test Festival" in names and "ZB only" not in names
    lv = client.post("/api/me/leave", json={"leave_type": "casual", "start_date": D(9), "end_date": D(11)}, headers=me).json()
    assert lv["days"] == 2 and [x["name"] for x in lv["holidays_in_range"]] == ["Test Festival"]
    assert client.get("/api/me/leave", headers=me).json()["balances"][0]["remaining"] == 10
    client.post("/api/holidays", json={"date": D(20), "name": "Another Festival"}, headers=admin)
    only = client.post("/api/me/leave", json={"leave_type": "earned", "start_date": D(20), "end_date": D(20)}, headers=me)
    assert only.status_code == 422 and "holidays" in only.json()["detail"]  # nothing to take leave for

    assert client.delete(f"/api/holidays/{h.json()['id']}", headers=admin).json()["deleted"]


def test_regularization_missed_out_and_full_day(client, world, auth, monkeypatch):
    me = _staff_login(client, world, auth)
    _set_manager(client, world, auth, "a1", "cr1@t.io")
    # a1 punched IN yesterday 09:00 IST (kiosk) and forgot OUT
    y = TODAY - timedelta(days=1)
    at = datetime(y.year, y.month, y.day, 9, 0, tzinfo=IST)
    assert client.post("/api/attendance", json=punch(world, "a1", at=at),
                       headers={"X-Device-Key": world.kiosk_key}).json()["status"] == "accepted"

    post = lambda **b: client.post("/api/me/regularizations", json=b, headers=me)  # noqa: E731
    assert post(date=y.isoformat(), kind="missed_in", in_time="08:00", reason="forgot it").status_code == 409
    assert post(date=y.isoformat(), kind="missed_out", out_time="08:30", reason="forgot it").status_code == 422  # before IN
    assert post(date=D(1), kind="full_day", in_time="09:00", out_time="18:00", reason="forgot it").status_code == 422
    assert post(date=y.isoformat(), kind="missed_out", out_time="18:00", reason="no").status_code == 422      # reason too short
    r = post(date=y.isoformat(), kind="missed_out", out_time="18:00", reason="phone battery died").json()
    assert r["status"] == "pending" and r["approver_name"] == "cr1"
    assert post(date=y.isoformat(), kind="missed_out", out_time="18:30", reason="again please").status_code == 409

    cr1 = auth("cr1@t.io")
    assert client.get("/api/team/summary", headers=cr1).json()["pending_regularization"] == 1
    pend = client.get("/api/team/regularizations", headers=cr1).json()
    assert pend[0]["day_punches"] == [{"punch_type": "in", "time": "09:00"}]
    assert client.post(f"/api/regularizations/{r['id']}/decide", json={"status": "approved"},
                       headers=auth("op1@t.io")).status_code == 404  # not the manager
    assert client.post(f"/api/team/regularizations/{r['id']}/decide", json={"status": "approved"}, headers=cr1).json()["status"] == "approved"

    hist = client.get("/api/me/attendance", headers=me).json()
    day = next(d for d in hist["days"] if d["date"] == y.isoformat())
    assert day["worked_seconds"] == 9 * 3600 and not day["missing_out"]
    assert [i["punch_type"] for i in hist["items"] if i["regularized"]] == ["out"]

    d2 = (TODAY - timedelta(days=2)).isoformat()
    r2 = post(date=d2, kind="full_day", in_time="10:00", out_time="09:00", reason="forgot both")
    assert r2.status_code == 422  # OUT before IN
    r2 = post(date=d2, kind="full_day", in_time="10:00", out_time="14:00", reason="forgot both").json()
    assert client.post(f"/api/team/regularizations/{r2['id']}/decide", json={"status": "rejected"}, headers=cr1).status_code == 422
    assert client.post(f"/api/team/regularizations/{r2['id']}/decide", json={"status": "rejected", "reason": "was absent"},
                       headers=cr1).json()["status"] == "rejected"
    r3 = post(date=d2, kind="full_day", in_time="10:00", out_time="14:00", reason="really forgot").json()
    assert client.post(f"/api/me/regularizations/{r3['id']}/cancel", headers=me).json()["status"] == "cancelled"

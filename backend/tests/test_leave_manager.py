"""Leave types, balances and reporting-manager approval (dashboard + user app)."""
from datetime import date, timedelta

D = lambda n: (date.today() + timedelta(days=n)).isoformat()  # noqa: E731


def _staff_login(client, world, auth, who="a1", email="a1@app.io"):
    h = auth("op1@t.io")
    r = client.post(f"/api/staff/{world.staff[who].id}/app-login", json={"email": email, "password": "Secret@123"}, headers=h)
    assert r.status_code == 200, r.text
    tok = client.post("/api/auth/login", json={"email": email, "password": "Secret@123"}).json()["token"]
    return {"Authorization": f"Bearer {tok}"}


def _set_manager(client, world, auth, who, manager_email):
    h = auth("admin@t.io")
    mgr = next(u for u in client.get("/api/staff/manager-candidates", headers=h).json() if u["email"] == manager_email)
    r = client.put(f"/api/staff/{world.staff[who].id}/manager", json={"manager_user_id": mgr["id"]}, headers=h)
    assert r.status_code == 200 and r.json()["manager_name"] == "cr1"


def test_staff_applies_and_only_manager_or_head_office_decides(client, world, auth):
    me = _staff_login(client, world, auth)
    _set_manager(client, world, auth, "a1", "cr1@t.io")
    mine = client.get("/api/me/leave", headers=me).json()
    assert mine["manager"]["name"] == "cr1"
    assert {b["code"]: b["remaining"] for b in mine["balances"]}["casual"] == 12

    lv = client.post("/api/me/leave", json={"leave_type": "casual", "start_date": D(3), "end_date": D(5)}, headers=me).json()
    assert lv["approver_name"] == "cr1" and lv["days"] == 3 and lv["applied_via"] == "app"
    assert client.get("/api/me/leave", headers=me).json()["balances"][0]["remaining"] == 9  # pending is held

    # station operator has leave.approve but a1 has a manager -> not theirs to decide (404, no leak)
    assert client.post(f"/api/leave/{lv['id']}/decide", json={"status": "approved"}, headers=auth("op1@t.io")).status_code == 404
    assert client.post(f"/api/leave/{lv['id']}/decide", json={"status": "approved"}, headers=me).status_code == 403  # own

    cr1 = auth("cr1@t.io")
    assert client.get("/api/team/summary", headers=cr1).json() == {"is_manager": True, "team_size": 1, "pending_leave": 1,
                                                                 "pending_regularization": 0}
    pending = client.get("/api/team/leave", headers=cr1).json()
    assert [p["id"] for p in pending] == [lv["id"]] and pending[0]["balance_after"] == 9
    assert client.post(f"/api/team/leave/{lv['id']}/decide", json={"status": "rejected"}, headers=cr1).status_code == 422
    done = client.post(f"/api/team/leave/{lv['id']}/decide", json={"status": "approved"}, headers=cr1).json()
    assert done["status"] == "approved" and done["decided_by_name"] == "cr1"
    assert client.get("/api/team/summary", headers=auth("cr2@t.io")).json()["is_manager"] is False

    lv2 = client.post("/api/me/leave", json={"leave_type": "earned", "start_date": D(20), "end_date": D(20)}, headers=me).json()
    assert client.post(f"/api/leave/{lv2['id']}/decide", json={"status": "rejected", "reason": "peak season"},
                       headers=auth("admin@t.io")).json()["status"] == "rejected"  # head office may step in


def test_rules_quota_overlap_reason_cancel(client, world, auth):
    me = _staff_login(client, world, auth)
    post = lambda **b: client.post("/api/me/leave", json=b, headers=me)  # noqa: E731
    assert post(leave_type="casual", start_date=D(1), end_date=D(13)).status_code == 409          # 13 > 12 days
    assert post(leave_type="sick", start_date=D(1), end_date=D(1)).status_code == 422             # reason required
    assert post(leave_type="nope", start_date=D(1), end_date=D(1)).status_code == 422
    assert post(leave_type="casual", start_date=D(-40), end_date=D(-40)).status_code == 422       # back-dated too far
    lv = post(leave_type="unpaid", start_date=D(2), end_date=D(4), reason="travel").json()
    assert post(leave_type="casual", start_date=D(4), end_date=D(6)).status_code == 409           # overlap
    assert client.post(f"/api/me/leave/{lv['id']}/cancel", headers=me).json()["status"] == "cancelled"
    assert post(leave_type="casual", start_date=D(4), end_date=D(6)).status_code == 201           # free again


def test_no_manager_falls_back_to_station_approver(client, world, auth):
    me = _staff_login(client, world, auth)
    lv = client.post("/api/me/leave", json={"leave_type": "casual", "start_date": D(2), "end_date": D(2)}, headers=me).json()
    assert lv["approver_user_id"] is None
    rows = client.get("/api/leave", headers=auth("op1@t.io")).json()
    assert rows[0]["can_decide"] is True
    assert client.post(f"/api/leave/{lv['id']}/decide", json={"status": "approved"}, headers=auth("op1@t.io")).json()["status"] == "approved"


def test_leave_types_config(client, world, auth):
    h = auth("admin@t.io")
    body = {"code": "comp_off", "name": "Compensatory Off", "annual_quota": 6, "requires_reason": True}
    assert client.put("/api/leave-types/comp_off", json=body, headers=h).json()["annual_quota"] == 6
    assert "comp_off" in [t["code"] for t in client.get("/api/leave-types", headers=auth("op1@t.io")).json()]
    assert client.put("/api/leave-types/comp_off", json=body, headers=auth("op1@t.io")).status_code == 403
    client.put("/api/leave-types/comp_off", json={**body, "active": False}, headers=h)
    assert "comp_off" not in [t["code"] for t in client.get("/api/leave-types", headers=h).json()]

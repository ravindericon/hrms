import uuid

import pytest
from fastapi.routing import APIRoute

from app.main import app
from tests.conftest import PW, kiosk_h

# self-onboarding is public by design (rate limited, switchable via the self_onboarding_enabled setting)
PUBLIC = {("/health", "GET"), ("/api/auth/login", "POST"),
          ("/api/onboarding/branches", "GET"), ("/api/onboarding/register", "POST"),
          ("/api/onboarding/deletion-request", "POST")}


def test_every_endpoint_requires_authentication(client, world):
    """No endpoint may assume a default role: anonymous callers get 401 everywhere except login/health."""
    checked = 0
    for r in app.routes:
        if not isinstance(r, APIRoute):
            continue
        for m in r.methods - {"HEAD", "OPTIONS"}:
            if (r.path, m) in PUBLIC:
                continue
            path = r.path
            for part in [p for p in path.split("/") if p.startswith("{")]:
                path = path.replace(part, str(uuid.uuid4()))
            resp = client.request(m, path)
            assert resp.status_code == 401, f"{m} {r.path} -> {resp.status_code}"
            checked += 1
    assert checked > 50


def test_login(client, world):
    assert client.post("/api/auth/login", json={"email": "op1@t.io", "password": "wrong"}).status_code == 401
    r = client.post("/api/auth/login", json={"email": "OP1@t.io", "password": PW})
    assert r.status_code == 200 and "staff.read" in r.json()["user"]["capabilities"]


def test_disabled_user_cannot_login(client, world, auth):
    from app.db import SessionLocal
    from app.models import User
    with SessionLocal() as db:
        db.query(User).filter(User.email == "op1@t.io").update({"status": "disabled"})
        db.commit()
    assert client.post("/api/auth/login", json={"email": "op1@t.io", "password": PW}).status_code == 401


def names(resp):
    return {s["name"] for s in resp.json()["items"]}


@pytest.mark.parametrize("email,expected", [
    ("super@t.io", {"a1", "a2", "b1", "c1"}), ("admin@t.io", {"a1", "a2", "b1", "c1"}), ("central@t.io", {"a1", "a2", "b1", "c1"}),
    ("amo@t.io", {"a1", "a2", "b1"}),          # region A only
    ("op1@t.io", {"a1", "a2"}),                 # station S1 only
    ("op3@t.io", {"c1"}),
    ("vendor1@t.io", {"a1", "b1"}),             # only own deployed staff, across stations
])
def test_staff_visibility_per_role(client, world, auth, email, expected):
    assert names(client.get("/api/staff", headers=auth(email))) == expected


def test_out_of_scope_staff_is_404(client, world, auth):
    assert client.get(f"/api/staff/{world.staff['c1'].id}", headers=auth("op1@t.io")).status_code == 404
    assert client.get(f"/api/staff/{world.staff['b1'].id}", headers=auth("vendor1@t.io")).status_code == 200
    assert client.get(f"/api/staff/{world.staff['a2'].id}", headers=auth("vendor1@t.io")).status_code == 404


def test_station_filter_outside_scope_forbidden(client, world, auth):
    assert client.get("/api/staff", params={"station_id": str(world.s3.id)}, headers=auth("op1@t.io")).status_code == 403
    assert client.get("/api/staff", params={"station_id": str(world.s2.id)}, headers=auth("op1@t.io")).status_code == 403
    assert client.get("/api/staff", params={"station_id": str(world.s2.id)}, headers=auth("amo@t.io")).status_code == 200


def test_station_list_scoped(client, world, auth):
    assert {s["code"] for s in client.get("/api/stations", headers=auth("op1@t.io")).json()} == {"S1"}
    assert {s["code"] for s in client.get("/api/stations", headers=auth("amo@t.io")).json()} == {"S1", "S2"}
    assert {s["code"] for s in client.get("/api/stations", headers=auth("central@t.io")).json()} == {"S1", "S2", "S3"}


def test_attendance_and_dashboard_scoping(client, world, auth):
    from tests.conftest import punch
    for who in ("a1", "b1"):
        h = {"X-Device-Key": world.kiosk_key}
        if who == "a1":
            assert client.post("/api/attendance", json=punch(world, who), headers=h).status_code == 200
    # b1 belongs to S2 -> needs an S2 device
    from app.db import SessionLocal
    from app.models import Device
    from app.security import new_device_key
    key, hsh = new_device_key()
    with SessionLocal() as db:
        db.add(Device(device_code="K2", station_id=world.s2.id, kind="kiosk", api_key_hash=hsh))
        db.commit()
    assert client.post("/api/attendance", json=punch(world, "b1"), headers={"X-Device-Key": key}).status_code == 200
    assert len(client.get("/api/attendance", headers=auth("op1@t.io")).json()["items"]) == 1
    assert len(client.get("/api/attendance", headers=auth("amo@t.io")).json()["items"]) == 2
    assert len(client.get("/api/attendance", headers=auth("vendor1@t.io")).json()["items"]) == 2
    assert len(client.get("/api/attendance", headers=auth("op3@t.io")).json()["items"]) == 0
    assert client.get("/api/attendance", params={"station_id": str(world.s2.id)}, headers=auth("op1@t.io")).status_code == 403


def test_capability_enforcement(client, world, auth):
    body = {"code": "NEW", "name": "New", "region_id": str(world.region_a.id)}
    assert client.post("/api/stations", json=body, headers=auth("op1@t.io")).status_code == 403
    assert client.post("/api/stations", json=body, headers=auth("amo@t.io")).status_code == 403
    assert client.post("/api/stations", json=body, headers=auth("vendor1@t.io")).status_code == 403
    assert client.post("/api/stations", json=body, headers=auth("central@t.io")).status_code == 201
    assert client.get("/api/audit-log", headers=auth("op1@t.io")).status_code == 403
    assert client.post(f"/api/staff/{world.staff['a1'].id}/blacklist", json={"reason": "valid reason"}, headers=auth("op1@t.io")).status_code == 403
    assert client.put("/api/settings", json={"long_leave_days": 9}, headers=auth("amo@t.io")).status_code == 403


def test_vendor_is_read_only(client, world, auth):
    h = auth("vendor1@t.io")
    body = {"employee_code": "ZZ1", "name": "x", "contact_number": "9999999999", "station_id": str(world.s1.id)}
    assert client.post("/api/staff", json=body, headers=h).status_code == 403
    assert client.post("/api/leave", json={}, headers=h).status_code == 403


def test_device_key_cannot_use_dashboard_endpoints(client, world):
    h = kiosk_h(world)
    assert client.get("/api/users", headers=h).status_code == 403
    assert client.get("/api/settings", headers=h).status_code == 403
    assert client.get("/api/stations", headers=h).status_code == 200  # scoped to its own station
    assert len(client.get("/api/stations", headers=h).json()) == 1


def test_admin_cannot_manage_admin_accounts_but_super_admin_can(client, world, auth):
    body = {"email": "new@t.io", "name": "N", "password": "Longpass1", "role": "admin"}
    assert client.post("/api/users", json=body, headers=auth("admin@t.io")).status_code == 403
    assert client.post("/api/users", json={**body, "role": "super_admin"}, headers=auth("admin@t.io")).status_code == 403
    assert client.post("/api/users", json={**body, "role": "station_operator"}, headers=auth("admin@t.io")).status_code == 201
    assert client.post("/api/users", json={**body, "email": "new2@t.io"}, headers=auth("super@t.io")).status_code == 201
    # admin cannot edit an existing admin / escalate
    users = {u["email"]: u for u in client.get("/api/users", headers=auth("super@t.io")).json()}
    other_admin = users["new2@t.io"]
    put = {"email": "new2@t.io", "name": "N", "role": "station_operator", "status": "active"}
    assert client.put(f"/api/users/{other_admin['id']}", json=put, headers=auth("admin@t.io")).status_code == 403
    op = users["op1@t.io"]
    assert client.put(f"/api/users/{op['id']}", json={**put, "email": "op1@t.io", "role": "admin"}, headers=auth("admin@t.io")).status_code == 403


def test_admin_can_create_roles_but_not_touch_protected_ones(client, world, auth):
    h = auth("admin@t.io")
    assert client.post("/api/roles", json={"name": "x_role", "label": "X", "scope_level": "station", "capabilities": []},
                       headers=h).status_code == 201
    assert client.post("/api/roles", json={"name": "y_role", "label": "Y", "scope_level": "global", "capabilities": [],
                                           "protected": True}, headers=h).status_code == 403
    assert client.put("/api/roles/super_admin", json={"name": "super_admin", "label": "SA", "scope_level": "global",
                                                      "capabilities": ["roles.manage"]}, headers=h).status_code == 403
    assert client.delete("/api/roles/admin", headers=h).status_code == 403


def test_new_role_without_code_change(client, world, auth):
    """Core Rule #10: a new role is just config -> capability list."""
    h = auth("super@t.io")
    role = {"name": "auditor", "label": "Auditor", "scope_level": "region", "capabilities": ["staff.read", "auditlog.read", "attendance.read"]}
    assert client.post("/api/roles", json=role, headers=h).status_code == 201
    assert client.post("/api/roles", json={**role, "capabilities": ["nope.cap"]}, headers=h).status_code in (409, 422)
    u = {"email": "aud@t.io", "name": "Aud", "password": "Longpass1", "role": "auditor", "scope_region_ids": [str(world.region_a.id)]}
    assert client.post("/api/users", json=u, headers=h).status_code == 201
    tok = client.post("/api/auth/login", json={"email": "aud@t.io", "password": "Longpass1"}).json()["token"]
    ah = {"Authorization": f"Bearer {tok}"}
    assert names(client.get("/api/staff", headers=ah)) == {"a1", "a2", "b1"}
    assert client.get("/api/audit-log", headers=ah).status_code == 200
    assert client.post("/api/staff", json={}, headers=ah).status_code == 403
    # capability edits take effect on the next request, no deploy
    client.put("/api/roles/auditor", json={**role, "capabilities": ["staff.read"]}, headers=h)
    assert client.get("/api/audit-log", headers=ah).status_code == 403


def test_cannot_delete_role_in_use_or_strip_own_roles_manage(client, world, auth):
    h = auth("super@t.io")
    assert client.delete("/api/roles/amo", headers=h).status_code == 409
    sa = client.get("/api/roles", headers=h).json()
    sa = next(r for r in sa if r["name"] == "super_admin")
    sa["capabilities"] = [c for c in sa["capabilities"] if c != "roles.manage"]
    assert client.put("/api/roles/super_admin", json=sa, headers=h).status_code == 409


def test_audit_log_scoped_for_non_global(client, world, auth):
    from app.audit import write_log
    from app.db import SessionLocal
    from app.models import Role
    with SessionLocal() as db:
        r = db.get(Role, "station_operator")
        r.capabilities = [*r.capabilities, "auditlog.read"]
        write_log(db, "system", "x_s1", "Station", "1", world.s1.id)
        write_log(db, "system", "x_s3", "Station", "3", world.s3.id)
        write_log(db, "system", "x_global", "System", "g")
        db.commit()
    acts = {i["action"] for i in client.get("/api/audit-log", headers=auth("op1@t.io")).json()["items"]}
    assert "x_s1" in acts and "x_s3" not in acts and "x_global" not in acts
    assert client.get("/api/audit-log", params={"station_id": str(world.s3.id)}, headers=auth("op1@t.io")).status_code == 403

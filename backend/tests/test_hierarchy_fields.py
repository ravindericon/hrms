import io
import pathlib
import re

from app.db import SessionLocal
from app.models import AuditLog, Staff, Station, User
from tests.conftest import PW


def staff_names(client, headers, **params):
    return {s["name"] for s in client.get("/api/staff", params=params, headers=headers).json()["items"]}


# ---------------------------------------------------------------- Region -> Control Room -> Station (+ AMO)
def test_control_room_scope(client, world, auth):
    assert staff_names(client, auth("cr1@t.io")) == {"a1", "a2", "b1"}      # CR1 supervises S1 + S2
    assert staff_names(client, auth("cr2@t.io")) == {"c1"}
    assert client.get("/api/staff", params={"station_id": str(world.s3.id)}, headers=auth("cr1@t.io")).status_code == 403
    assert {s["code"] for s in client.get("/api/stations", headers=auth("cr1@t.io")).json()} == {"S1", "S2"}
    assert {c["code"] for c in client.get("/api/control-rooms", headers=auth("cr1@t.io")).json()} == {"CR1"}


def test_amo_scope_follows_station_mapping(client, world, auth):
    assert staff_names(client, auth("amo@t.io")) == {"a1", "a2", "b1"}
    with SessionLocal() as db:
        amo = db.query(User).filter(User.email == "amo@t.io").one()
        db.get(Station, world.s2.id).amo_user_id = None      # S2 re-mapped away from this AMO
        db.get(Station, world.s3.id).amo_user_id = amo.id    # ... and S3 mapped to them
        db.commit()
    assert staff_names(client, auth("amo@t.io")) == {"a1", "a2", "c1"}


def test_station_hierarchy_validation(client, world, auth):
    h = auth("central@t.io")
    base = {"code": "N1", "name": "New", "region_id": str(world.region_a.id)}
    ok = client.post("/api/stations", json={**base, "control_room_id": str(world.cr1.id)}, headers=h)
    assert ok.status_code == 201 and ok.json()["control_room_id"] == str(world.cr1.id)
    assert client.post("/api/stations", json={**base, "code": "N2", "control_room_id": str(world.cr2.id)}, headers=h).status_code == 422  # CR2 is in region B
    with SessionLocal() as db:
        op_id = str(db.query(User).filter(User.email == "op1@t.io").one().id)
        amo_id = str(db.query(User).filter(User.email == "amo@t.io").one().id)
    assert client.post("/api/stations", json={**base, "code": "N3", "amo_user_id": op_id}, headers=h).status_code == 422   # not an AMO
    r = client.post("/api/stations", json={**base, "code": "N4", "amo_user_id": amo_id}, headers=h)
    assert r.status_code == 201 and r.json()["amo_user_id"] == amo_id
    assert staff_names(client, auth("amo@t.io")) == {"a1", "a2", "b1"}                                           # new station has no staff yet
    assert client.post("/api/stations", json={**base, "code": "N5", "control_room_id": "00000000-0000-0000-0000-000000000001"}, headers=h).status_code == 404


def test_control_room_and_region_management(client, world, auth):
    h = auth("central@t.io")
    r = client.post("/api/control-rooms", json={"code": "CR9", "name": "CR Nine", "region_id": str(world.region_a.id)}, headers=h)
    assert r.status_code == 201
    assert client.post("/api/control-rooms", json={"code": "CR9", "name": "dup", "region_id": str(world.region_a.id)}, headers=h).status_code == 409
    assert client.post("/api/control-rooms", json={"code": "CRX", "name": "x", "region_id": str(world.region_a.id)}, headers=auth("op1@t.io")).status_code == 403
    # a control room that still has stations cannot move region
    assert client.put(f"/api/control-rooms/{world.cr1.id}", json={"code": "CR1", "name": "CR1", "region_id": str(world.region_b.id)}, headers=h).status_code == 409
    assert client.put(f"/api/control-rooms/{r.json()['id']}", json={"code": "CR9", "name": "Renamed", "region_id": str(world.region_b.id)}, headers=h).status_code == 200
    assert {x["code"] for x in client.get("/api/regions", headers=h).json()} == {"ZA", "ZB"}
    assert client.post("/api/regions", json={"code": "R3", "name": "Region 3", "support_contact": "x"}, headers=h).status_code == 201


def test_user_can_be_scoped_to_control_room(client, world, auth):
    h = auth("super@t.io")
    body = {"email": "crnew@t.io", "name": "CR", "password": "Longpass1", "role": "control_room", "scope_control_room_ids": [str(world.cr2.id)]}
    assert client.post("/api/users", json=body, headers=h).status_code == 201
    tok = client.post("/api/auth/login", json={"email": "crnew@t.io", "password": "Longpass1"}).json()["token"]
    assert staff_names(client, {"Authorization": f"Bearer {tok}"}) == {"c1"}


# ---------------------------------------------------------------- configurable staff fields
def add_field(client, h, **kw):
    body = {"key": "blood_group", "label": "Blood group", "field_type": "select", "options": ["A+", "B+", "O+"], **kw}
    return client.post("/api/staff-fields", json=body, headers=h)


def new_staff(client, world, h, code="F1", **custom):
    return client.post("/api/staff", json={"employee_code": code, "name": "Field Test", "contact_number": "9876543210",
                                           "station_id": str(world.s1.id), "custom_fields": custom}, headers=h)


def test_only_authorised_roles_configure_fields(client, world, auth):
    assert add_field(client, auth("op1@t.io")).status_code == 403
    assert add_field(client, auth("amo@t.io")).status_code == 403
    assert add_field(client, auth("admin@t.io")).status_code == 201
    assert add_field(client, auth("admin@t.io")).status_code == 409                 # duplicate key


def test_field_definition_validation(client, world, auth):
    h = auth("central@t.io")
    assert add_field(client, h, key="Bad Key").status_code == 422
    assert add_field(client, h, key="name").status_code == 422                       # built-in
    assert add_field(client, h, key="x1", options=[]).status_code == 422             # select needs options
    assert add_field(client, h, key="x2", field_type="blob").status_code == 422
    assert add_field(client, h).status_code == 201
    upd = {"key": "blood_group", "label": "Blood group", "field_type": "text"}
    assert client.put("/api/staff-fields/blood_group", json=upd, headers=h).status_code == 409   # type is immutable


def test_values_validated_on_create_and_patch(client, world, auth):
    h = auth("central@t.io")
    add_field(client, h)
    add_field(client, h, key="age", label="Age", field_type="number", options=[])
    add_field(client, h, key="joined", label="Joined", field_type="date", options=[])
    add_field(client, h, key="uniform", label="Uniform issued", field_type="boolean", options=[])
    add_field(client, h, key="emergency_contact", label="Emergency contact", field_type="text", options=[], required=True)

    assert new_staff(client, world, h).status_code == 422                              # required missing
    assert new_staff(client, world, h, emergency_contact="Mum", blood_group="Z+").status_code == 422
    assert new_staff(client, world, h, emergency_contact="Mum", age="abc").status_code == 422
    assert new_staff(client, world, h, emergency_contact="Mum", joined="31/01/2026").status_code == 422
    assert new_staff(client, world, h, emergency_contact="Mum", nonexistent="x").status_code == 422
    r = new_staff(client, world, h, emergency_contact="Mum", blood_group="O+", age="31", joined="2026-01-31", uniform="yes")
    assert r.status_code == 201
    assert r.json()["custom_fields"] == {"emergency_contact": "Mum", "blood_group": "O+", "age": 31, "joined": "2026-01-31", "uniform": True}
    sid = r.json()["id"]
    p = client.patch(f"/api/staff/{sid}", json={"custom_fields": {"age": 32, "blood_group": ""}}, headers=h)   # merge; blank clears
    assert p.status_code == 200 and p.json()["custom_fields"]["age"] == 32 and "blood_group" not in p.json()["custom_fields"]
    assert p.json()["custom_fields"]["emergency_contact"] == "Mum"
    assert client.patch(f"/api/staff/{sid}", json={"custom_fields": {"emergency_contact": ""}}, headers=h).status_code == 200  # partial update never re-requires
    assert client.get(f"/api/staff/{sid}", headers=auth("op1@t.io")).json()["custom_fields"]["age"] == 32


def test_archive_keeps_values_purge_removes_them(client, world, auth):
    h = auth("central@t.io")
    add_field(client, h)
    add_field(client, h, key="age", label="Age", field_type="number", options=[])
    sid = new_staff(client, world, h, blood_group="A+", age=40).json()["id"]

    assert client.delete("/api/staff-fields/blood_group", headers=h).json()["purged"] is False          # archive
    assert [f["key"] for f in client.get("/api/staff-fields", headers=h).json()] == ["age"]             # hidden from forms
    assert "blood_group" in [f["key"] for f in client.get("/api/staff-fields", params={"include_inactive": True}, headers=h).json()]
    assert client.get(f"/api/staff/{sid}", headers=h).json()["custom_fields"]["blood_group"] == "A+"   # data retained
    assert new_staff(client, world, h, code="F2", blood_group="A+").status_code == 422                  # archived field can't be written
    assert client.put("/api/staff-fields/blood_group", json={"key": "blood_group", "label": "Blood group", "field_type": "select",
                                                              "options": ["A+"], "active": True}, headers=h).status_code == 200   # re-activate
    assert new_staff(client, world, h, code="F3", blood_group="A+").status_code == 201

    r = client.delete("/api/staff-fields/blood_group", params={"purge": True}, headers=h).json()
    assert r["purged"] is True and r["values_removed"] == 2
    assert "blood_group" not in client.get(f"/api/staff/{sid}", headers=h).json()["custom_fields"]
    assert client.get(f"/api/staff/{sid}", headers=h).json()["custom_fields"]["age"] == 40
    with SessionLocal() as db:
        acts = {l.action for l in db.query(AuditLog).filter(AuditLog.action.like("staff_field%")).all()}
    assert {"staff_field_add", "staff_field_archive", "staff_field_update", "staff_field_purge"} <= acts


def test_bulk_upload_and_template_include_custom_fields(client, world, auth):
    h = auth("op1@t.io")
    add_field(client, auth("central@t.io"))
    add_field(client, auth("central@t.io"), key="age", label="Age", field_type="number", options=[], required=True)
    tpl = client.get("/api/staff/bulk-template", headers=h).text.splitlines()[0]
    assert tpl.endswith("age,blood_group")  # sorted by sort_order, then key
    csv = ("employee_code,name,contact_number,station_code,vendor_code,blood_group,age\n"
           "C1X,Good,9000000001,S1,V1,O+,30\n"
           "C2X,Bad Group,9000000002,S1,V1,ZZ,30\n"
           "C3X,No Age,9000000003,S1,V1,A+,\n"
           "C4X,Bad Age,9000000004,S1,V1,B+,abc\n").encode()
    r = client.post("/api/staff/bulk-upload", files={"file": ("s.csv", io.BytesIO(csv), "text/csv")}, headers=h).json()
    assert (r["imported"], r["failed"]) == (1, 3)
    assert {f["row"] for f in r["failures"]} == {3, 4, 5}
    with SessionLocal() as db:
        assert db.query(Staff).filter(Staff.employee_code == "C1X").one().custom_fields == {"blood_group": "O+", "age": 30}


def test_station_staff_report_shows_list_fields(client, world, auth):
    h = auth("central@t.io")
    add_field(client, h, show_in_list=True)
    new_staff(client, world, h, blood_group="B+")
    rep = client.get("/api/reports/station_staff", headers=h).json()
    assert {"Control Room", "AMO", "Blood group"} <= set(rep["columns"])
    row = next(r for r in rep["rows"] if r[rep["columns"].index("Emp Code")] == "F1")
    assert row[rep["columns"].index("Blood group")] == "B+" and row[rep["columns"].index("Control Room")] == "Control Room 1"
    assert row[rep["columns"].index("AMO")] == "amo"


def test_fields_visible_to_scoped_users_read_only(client, world, auth):
    add_field(client, auth("central@t.io"))
    assert [f["key"] for f in client.get("/api/staff-fields", headers=auth("op1@t.io")).json()] == ["blood_group"]
    assert client.get("/api/staff-fields", params={"include_inactive": True}, headers=auth("op1@t.io")).status_code == 200  # flag ignored without capability


# ---------------------------------------------------------------- branding
def test_no_vendor_branding_in_project_sources():
    root = pathlib.Path(__file__).resolve().parents[2]
    pat = re.compile(r"\bigl\b", re.I)
    hits = []
    for base in ("backend/app", "backend/alembic", "frontend/src", "docs"):
        for f in (root / base).rglob("*"):
            if f.is_file() and f.suffix in {".py", ".jsx", ".js", ".css", ".md", ".html"} and pat.search(f.read_text(encoding="utf-8", errors="ignore")):
                hits.append(str(f.relative_to(root)))
    for f in ("README.md", "frontend/index.html"):
        if pat.search((root / f).read_text(encoding="utf-8")):
            hits.append(f)
    assert not hits, hits


# ---------------------------------------------------------------- control-room logins
def test_each_control_room_has_its_own_users(client, world, auth):
    h = auth("central@t.io")
    mk = lambda cr, email: client.post(f"/api/control-rooms/{cr.id}/users", json={"email": email, "name": email.split("@")[0], "password": "Longpass1"}, headers=h)  # noqa: E731
    assert mk(world.cr1, "u1@t.io").status_code == 201
    assert mk(world.cr1, "u2@t.io").status_code == 201
    assert mk(world.cr2, "u3@t.io").status_code == 201
    assert mk(world.cr2, "u3@t.io").status_code == 409                       # duplicate email
    assert {u["email"] for u in client.get(f"/api/control-rooms/{world.cr1.id}/users", headers=h).json()} == {"cr1@t.io", "u1@t.io", "u2@t.io"}
    assert {u["email"] for u in client.get(f"/api/control-rooms/{world.cr2.id}/users", headers=h).json()} == {"cr2@t.io", "u3@t.io"}

    def login(email):
        t = client.post("/api/auth/login", json={"email": email, "password": "Longpass1"}).json()["token"]
        return {"Authorization": f"Bearer {t}"}
    assert staff_names(client, login("u1@t.io")) == {"a1", "a2", "b1"}      # CR1 stations only
    assert staff_names(client, login("u3@t.io")) == {"c1"}
    assert client.get("/api/staff", params={"station_id": str(world.s3.id)}, headers=login("u2@t.io")).status_code == 403


def test_control_room_user_rules(client, world, auth):
    h = auth("central@t.io")
    body = {"email": "x@t.io", "name": "X", "password": "Longpass1"}
    assert client.post(f"/api/control-rooms/{world.cr1.id}/users", json={**body, "role": "station_operator"}, headers=h).status_code == 422
    assert client.post(f"/api/control-rooms/{world.cr1.id}/users", json=body, headers=auth("op1@t.io")).status_code == 403
    assert client.post("/api/control-rooms/00000000-0000-0000-0000-000000000009/users", json=body, headers=h).status_code == 404
    # generic user endpoint: a control-room user must be tied to a control room
    s = auth("super@t.io")
    assert client.post("/api/users", json={"email": "y@t.io", "name": "Y", "password": "Longpass1", "role": "control_room"}, headers=s).status_code == 422

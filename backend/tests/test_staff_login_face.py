"""Adding staff with an app login, and registering a face from a photo on the dashboard."""
import pytest

from app import face_engine
from app.db import SessionLocal
from app.models import Staff, User
from tests.conftest import emb


def _body(world, **kw):
    return {"employee_code": "NEW1", "name": "New Person", "contact_number": "9876500001",
            "station_id": str(world.s1.id), **kw}


@pytest.fixture()
def fake_face(monkeypatch):
    monkeypatch.setattr(face_engine, "EMBEDDING_DIMS", 128)
    monkeypatch.setattr(face_engine, "embed", lambda image: (emb(int(image[:3])), {"det_score": 0.9}))


def test_create_staff_with_login(client, world, auth):
    r = client.post("/api/staff", json=_body(world, app_email="New.Person@t.io", app_password="Secret@123"), headers=auth("admin@t.io"))
    assert r.status_code == 201, r.text
    assert r.json()["app_login_email"] == "new.person@t.io" and r.json()["app_login_role"] == "staff"
    assert "Secret@123" not in r.text
    login = client.post("/api/auth/login", json={"email": "new.person@t.io", "password": "Secret@123"})
    assert login.status_code == 200 and login.json()["user"]["role"] == "staff"
    me = client.get("/api/me", headers={"Authorization": f"Bearer {login.json()['token']}"})
    assert me.status_code == 200


def test_login_is_optional_but_needs_both_parts(client, world, auth):
    h = auth("admin@t.io")
    assert client.post("/api/staff", json=_body(world, app_email="a@t.io"), headers=h).status_code == 422
    assert client.post("/api/staff", json=_body(world, app_password="Secret@123"), headers=h).status_code == 422
    assert client.post("/api/staff", json=_body(world, app_email="a@t.io", app_password="short"), headers=h).status_code == 422
    r = client.post("/api/staff", json=_body(world), headers=h)
    assert r.status_code == 201 and r.json()["app_login_email"] is None


def test_taken_email_creates_nothing(client, world, auth):
    h = auth("admin@t.io")
    with SessionLocal() as db:
        taken = db.query(User).first().email
    r = client.post("/api/staff", json=_body(world, app_email=taken, app_password="Secret@123"), headers=h)
    assert r.status_code == 409
    with SessionLocal() as db:
        assert db.query(Staff).filter(Staff.employee_code == "NEW1").count() == 0


def test_face_photo(client, world, auth, fake_face):
    h = auth("admin@t.io")
    sid = client.post("/api/staff", json=_body(world), headers=h).json()["id"]
    pic = lambda n: {"image_base64": f"{n}" + "x" * 200}  # noqa: E731
    assert client.put(f"/api/staff/{sid}/face-photo", json=pic(777), headers=h).status_code == 200
    assert client.get(f"/api/staff/{sid}", headers=h).json()["has_face_template"] is True
    assert client.put(f"/api/staff/{sid}/face-photo", json=pic(777), headers=h).status_code == 200  # replacing own face
    other = client.post("/api/staff", json=_body(world, employee_code="NEW2"), headers=h).json()["id"]
    assert client.put(f"/api/staff/{other}/face-photo", json=pic(777), headers=h).status_code == 409  # someone else's

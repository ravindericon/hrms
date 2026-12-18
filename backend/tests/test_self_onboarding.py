"""Mobile self-onboarding: public branch list, register -> pending KYC login, duplicate guards, HR activation."""
import uuid
from datetime import datetime, timezone

import pytest

from app import face_engine
from app.db import SessionLocal
from app.models import Staff, SystemSetting
from app.routers import onboarding
from tests.conftest import emb


@pytest.fixture()
def fake_face(monkeypatch):
    """The test world uses 128-d templates; the 'image' string picks which embedding the fake engine returns."""
    monkeypatch.setattr(face_engine, "EMBEDDING_DIMS", 128)
    monkeypatch.setattr(face_engine, "embed", lambda image: (emb(int(image[:3])), {"det_score": 0.9}))
    onboarding._hits.clear()


def body(world, **kw) -> dict:
    return {"name": "Ravi Kumar", "email": "ravi.new@t.io", "contact_number": "+91 98765 43210", "password": "secret123",
            "station_id": str(world.s1.id), "department": "Operations", "image_base64": "777" + "x" * 200,
            "liveness": {"blink": True}, **kw}


def test_public_branch_list(client, world):
    r = client.get("/api/onboarding/branches")
    assert r.status_code == 200
    assert {b["code"] for b in r.json()} == {"S1", "S2", "S3"}
    assert set(r.json()[0]) == {"id", "code", "name"}  # nothing else leaks without a login


def test_register_creates_pending_login_with_face(client, world, fake_face):
    r = client.post("/api/onboarding/register", json=body(world))
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["status"] == "pending_kyc" and out["employee_code"].startswith("EMP")
    h = {"Authorization": f"Bearer {out['token']}"}
    me = client.get("/api/me", headers=h).json()
    assert me["staff"]["status"] == "pending_kyc" and me["staff"]["has_face_template"] is True
    with SessionLocal() as db:
        s = db.query(Staff).filter(Staff.employee_code == out["employee_code"]).one()
        assert s.enrolled_via == "mobile_self_onboard" and s.contact_number == "9876543210"
    # can sign in again with the chosen password
    assert client.post("/api/auth/login", json={"email": "ravi.new@t.io", "password": "secret123"}).status_code == 200
    # punches are recorded but rejected until HR activates
    p = client.post("/api/me/punch", headers=h, json={
        "client_uuid": str(uuid.uuid4()), "punch_type": "in", "captured_at": datetime.now(timezone.utc).isoformat(),
        "image_base64": "777" + "x" * 200, "gps_lat": 28.62, "gps_lon": 77.38, "gps_accuracy_m": 10})
    assert p.json()["status"] == "rejected" and "pending_kyc" in p.json()["reject_reason"]


def test_duplicates_are_refused(client, world, fake_face):
    assert client.post("/api/onboarding/register", json=body(world)).status_code == 201
    r = client.post("/api/onboarding/register", json=body(world, contact_number="9123456789", image_base64="778" + "x" * 200))
    assert r.status_code == 409 and "email" in r.json()["detail"]
    r = client.post("/api/onboarding/register", json=body(world, email="other@t.io", image_base64="779" + "x" * 200))
    assert r.status_code == 409 and "mobile" in r.json()["detail"]
    # same face as existing staff a1 (seed 1) under a new email/phone
    r = client.post("/api/onboarding/register", json=body(world, email="x2@t.io", contact_number="9000000001",
                                                          image_base64="001" + "x" * 200))
    assert r.status_code == 409 and "face" in r.json()["detail"]


def test_validation_and_switch_off(client, world, fake_face):
    assert client.post("/api/onboarding/register", json=body(world, contact_number="12345")).status_code == 422
    assert client.post("/api/onboarding/register", json=body(world, password="onlyletters")).status_code == 422
    assert client.post("/api/onboarding/register", json=body(world, station_id=str(uuid.uuid4()))).status_code == 404
    with SessionLocal() as db:
        db.add(SystemSetting(key="self_onboarding_enabled", value={"v": False}))
        db.commit()
    assert client.get("/api/onboarding/branches").status_code == 403
    assert client.post("/api/onboarding/register", json=body(world)).status_code == 403


def test_hr_activates_after_document_check(client, world, fake_face, auth):
    out = client.post("/api/onboarding/register", json=body(world)).json()
    h = auth("admin@t.io")
    pending = client.get("/api/staff", params={"status": "pending_kyc"}, headers=h).json()["items"]
    sid = next(s["id"] for s in pending if s["employee_code"] == out["employee_code"])
    assert client.post(f"/api/staff/{sid}/activate", headers=h).status_code == 409  # no verified document yet
    doc = client.post(f"/api/staff/{sid}/documents", json={"doc_type": "aadhaar"}, headers=h).json()
    assert client.post(f"/api/staff/documents/{doc['id']}/verify", json={"status": "verified"}, headers=h).status_code == 200
    r = client.post(f"/api/staff/{sid}/activate", headers=h)
    assert r.status_code == 200 and r.json()["status"] == "active"


def test_rate_limit(client, world, fake_face):
    codes = [client.post("/api/onboarding/register", json=body(world, email=f"r{i}@t.io", contact_number=f"98000000{i:02d}",
                                                              image_base64=f"{500 + i}" + "x" * 200)).status_code
             for i in range(12)]
    assert codes[:10] == [201] * 10 and codes[10:] == [429, 429]


def test_account_deletion_request_in_app_and_on_web(client, world, fake_face, auth):
    from app.models import ComplianceAlert
    out = client.post("/api/onboarding/register", json=body(world)).json()
    h = {"Authorization": f"Bearer {out['token']}"}
    r = client.post("/api/me/deletion-request", json={"reason": "Leaving the company"}, headers=h)
    assert r.status_code == 200 and r.json()["requested"] is True
    # web form: same answer whether or not the email exists (no account enumeration)
    known = client.post("/api/onboarding/deletion-request", json={"email": "ravi.new@t.io"}).json()
    unknown = client.post("/api/onboarding/deletion-request", json={"email": "nobody@t.io"}).json()
    assert known == unknown
    with SessionLocal() as db:
        a = db.query(ComplianceAlert).filter(ComplianceAlert.kind == "deletion_request").one()
        assert a.status == "open" and a.severity == "high" and a.detail["via"] == "web"
    # HR sees it, and the nightly compliance run does not auto-clear it
    adm = auth("admin@t.io")
    client.post("/api/automation/compliance/run", headers=adm)
    items = client.get("/api/compliance/alerts", params={"kind": "deletion_request"}, headers=adm).json()["items"]
    assert len(items) == 1 and items[0]["kind_label"] == "Account deletion request"

import io
import uuid

from sqlalchemy import text

from app import biometric
from app.db import SessionLocal
from app.models import AuditLog, FaceTemplate
from tests.conftest import emb, kiosk_h


def actions(*names):
    with SessionLocal() as db:
        return [l for l in db.query(AuditLog).filter(AuditLog.action.in_(names)).all()]


# ---------------------------------------------------------------- face template storage
def test_template_is_encrypted_in_separate_schema(client, world):
    with SessionLocal() as db:
        raw = db.execute(text("SELECT template_encrypted FROM biometric.face_templates WHERE staff_id = :i"), {"i": world.staff["a1"].id}).scalar()
        assert bytes(raw).startswith(b"gAAAA")                       # Fernet token
        assert str(emb(1)[0]).encode() not in bytes(raw)              # no plaintext floats
        assert db.execute(text("SELECT count(*) FROM information_schema.columns WHERE table_name='staff' AND column_name ILIKE '%templ%'")).scalar() == 1  # only has_face_template flag
        assert db.execute(text("SELECT to_regclass('public.face_templates')")).scalar() is None
        v = biometric.decrypt_vector(raw)
        assert abs(float((v ** 2).sum()) - 1.0) < 1e-9                # normalised vector round-trips


def test_key_rotation(client, world):
    from cryptography.fernet import Fernet
    from app.config import settings
    old = settings.biometric_keys
    new_key = Fernet.generate_key().decode()
    try:
        biometric.reset_keys_cache()
        with SessionLocal() as db:
            blob = db.get(FaceTemplate, world.staff["a1"].id).template_encrypted
        settings.biometric_keys = new_key + ",ignored"  # invalid second key -> must fail loudly rather than silently
        biometric.reset_keys_cache()
        try:
            biometric.decrypt_vector(blob)
            raise AssertionError("decrypting with unrelated keys must fail")
        except Exception as e:  # noqa: BLE001
            assert not isinstance(e, AssertionError)
    finally:
        settings.biometric_keys = old
        biometric.reset_keys_cache()


def test_staff_endpoints_never_return_template(client, world, auth):
    body = client.get(f"/api/staff/{world.staff['a1'].id}", headers=auth("op1@t.io")).text
    assert "template" not in body.replace("has_face_template", "")


def test_enroll_validates_and_audits(client, world, auth):
    h = auth("op1@t.io")
    sid = world.staff["a1"].id
    assert client.put(f"/api/staff/{sid}/face", json={"embedding": [1, 2, 3]}, headers=h).status_code == 422
    assert client.put(f"/api/staff/{sid}/face", json={"embedding": [0.0] * 128}, headers=h).status_code == 422
    r = client.put(f"/api/staff/{sid}/face", json={"embedding": emb(50)}, headers=h)
    assert r.status_code == 200 and r.json()["version"] == 2
    assert len(actions("face_template_enroll")) == 1


def test_enroll_denied_outside_scope(client, world, auth):
    assert client.put(f"/api/staff/{world.staff['c1'].id}/face", json={"embedding": emb(5)}, headers=auth("op1@t.io")).status_code == 404


def test_template_delete_requires_reason_capability_and_logs(client, world, auth):
    sid = world.staff["a1"].id
    assert client.request("DELETE", f"/api/staff/{sid}/face", json={"reason": "off boarding"}, headers=auth("op1@t.io")).status_code == 403
    h = auth("central@t.io")
    assert client.request("DELETE", f"/api/staff/{sid}/face", json={"reason": "x"}, headers=h).status_code == 422
    assert client.request("DELETE", f"/api/staff/{sid}/face", json={"reason": "staff off-boarded"}, headers=h).status_code == 200
    (log,) = actions("face_template_delete")
    assert log.reason == "staff off-boarded" and log.station_id == world.s1.id and log.actor_user_id != "system"
    with SessionLocal() as db:
        assert db.get(FaceTemplate, sid) is None
    assert client.request("DELETE", f"/api/staff/{sid}/face", json={"reason": "again again"}, headers=h).status_code == 404


def test_identify_is_station_scoped(client, world):
    h = kiosk_h(world)
    r = client.post("/api/face/identify", json={"station_id": str(world.s1.id), "face_embedding": emb(2)}, headers=h).json()
    assert r["matched"] and r["staff"]["name"] == "a2"
    r = client.post("/api/face/identify", json={"station_id": str(world.s1.id), "face_embedding": emb(4)}, headers=h).json()
    assert not r["matched"]  # c1's face (other station) is not in S1's roster
    assert client.post("/api/face/identify", json={"station_id": str(world.s3.id), "face_embedding": emb(4)}, headers=h).status_code == 403


# ---------------------------------------------------------------- blacklist / whitelist / lifecycle
def test_blacklist_whitelist_require_reason_and_log(client, world, auth):
    sid = world.staff["a1"].id
    h = auth("amo@t.io")
    assert client.post(f"/api/staff/{sid}/blacklist", json={"reason": "no"}, headers=h).status_code == 422
    r = client.post(f"/api/staff/{sid}/blacklist", json={"reason": "Misconduct at station"}, headers=h)
    assert r.status_code == 200 and r.json()["status"] == "blacklisted"
    assert client.post(f"/api/staff/{sid}/blacklist", json={"reason": "Misconduct again"}, headers=h).status_code == 409
    r = client.post(f"/api/staff/{sid}/whitelist", json={"reason": "Cleared after inquiry"}, headers=h)
    assert r.json()["status"] == "active"
    logs = {l.action: l for l in actions("staff_blacklist", "staff_whitelist")}
    assert logs["staff_blacklist"].reason == "Misconduct at station" and logs["staff_blacklist"].station_id == world.s1.id
    assert logs["staff_whitelist"].reason == "Cleared after inquiry"


def test_blacklist_out_of_scope(client, world, auth):
    assert client.post(f"/api/staff/{world.staff['c1'].id}/blacklist", json={"reason": "valid reason"}, headers=auth("amo@t.io")).status_code == 404


def test_kyc_activation_flow(client, world, auth):
    h = auth("op1@t.io")
    body = {"employee_code": "N1", "name": "New Hire", "contact_number": "9876543210", "station_id": str(world.s1.id)}
    s = client.post("/api/staff", json=body, headers=h).json()
    assert s["status"] == "pending_kyc"
    assert client.post("/api/staff", json=body, headers=h).status_code == 409   # duplicate code
    assert client.post(f"/api/staff/{s['id']}/activate", headers=h).status_code == 409   # no face
    client.put(f"/api/staff/{s['id']}/face", json={"embedding": emb(60)}, headers=h)
    assert client.post(f"/api/staff/{s['id']}/activate", headers=h).status_code == 409   # no verified doc
    d = client.post(f"/api/staff/{s['id']}/documents", json={"doc_type": "aadhaar", "expiry_date": "2030-01-01"}, headers=h).json()
    assert client.post(f"/api/staff/documents/{d['id']}/verify", json={"status": "rejected"}, headers=h).status_code == 422
    assert client.post(f"/api/staff/documents/{d['id']}/verify", json={"status": "verified"}, headers=h).status_code == 200
    assert client.post(f"/api/staff/{s['id']}/activate", headers=h).json()["status"] == "active"
    assert client.post("/api/staff", json={**body, "employee_code": "N2", "station_id": str(world.s3.id)}, headers=h).status_code == 403
    assert client.post("/api/staff", json={**body, "employee_code": "N3", "contact_number": "abc"}, headers=h).status_code == 422


def test_pending_kyc_staff_cannot_punch(client, world, auth):
    h = auth("op1@t.io")
    s = client.post("/api/staff", json={"employee_code": "N9", "name": "P", "contact_number": "9876543210", "station_id": str(world.s1.id)}, headers=h).json()
    client.put(f"/api/staff/{s['id']}/face", json={"embedding": emb(61)}, headers=h)
    from tests.conftest import NOW
    b = {"client_uuid": str(uuid.uuid4()), "staff_id": s["id"], "station_id": str(world.s1.id), "punch_type": "in", "capture_method": "kiosk",
         "captured_at": NOW().isoformat(), "face_embedding": emb(61)}
    assert client.post("/api/attendance", json=b, headers=kiosk_h(world)).json()["reject_reason"] == "staff_pending_kyc"


def test_deactivate_logs(client, world, auth):
    sid = world.staff["a1"].id
    assert client.post(f"/api/staff/{sid}/deactivate", json={"reason": "Contract ended"}, headers=auth("op1@t.io")).json()["status"] == "inactive"
    assert actions("staff_deactivate")[0].reason == "Contract ended"


def test_role_change_is_logged(client, world, auth):
    h = auth("super@t.io")
    client.post("/api/roles", json={"name": "r1", "label": "R1", "scope_level": "station", "capabilities": ["staff.read"]}, headers=h)
    client.put("/api/roles/r1", json={"name": "r1", "label": "R1", "scope_level": "station", "capabilities": ["staff.read", "staff.write"]}, headers=h)
    logs = actions("role_change")
    assert len(logs) == 2 and logs[-1].detail is not None


# ---------------------------------------------------------------- bulk upload
def csv_bytes(rows):
    return ("employee_code,name,contact_number,station_code,vendor_code\n" + "\n".join(rows)).encode()


def upload(client, headers, content, name="staff.csv"):
    return client.post("/api/staff/bulk-upload", files={"file": (name, io.BytesIO(content), "text/csv")}, headers=headers)


def test_bulk_upload_partial_failure_does_not_abort(client, world, auth):
    rows = ["U1,Good One,9000000001,S1,V1",
            "U2,Bad Phone,12,S1,V1",
            "U3,Bad Station,9000000003,NOPE,V1",
            "U4,Good Two,9000000004,S1,",
            "A1,Duplicate Code,9000000005,S1,V1",       # already exists
            "U6,,9000000006,S1,V1",                       # missing name
            "U7,Bad Vendor,9000000007,S1,VX",
            "U8,Other Station,9000000008,S3,V1",          # outside operator scope
            "U9,Good Three,9000000009,S1,V2"]
    r = upload(client, auth("op1@t.io"), csv_bytes(rows)).json()
    assert (r["total_rows"], r["imported"], r["failed"]) == (9, 3, 6)
    by_row = {f["row"]: f["error"] for f in r["failures"]}
    assert "contact_number" in by_row[3] and "station_code" in by_row[4] and "duplicate" in by_row[6]
    assert "missing" in by_row[7] and "vendor_code" in by_row[8] and "scope" in by_row[9]
    # re-upload: the good rows are now duplicates, still no abort
    r2 = upload(client, auth("op1@t.io"), csv_bytes(rows)).json()
    assert r2["imported"] == 0 and r2["failed"] == 9
    names = {s["employee_code"] for s in client.get("/api/staff", params={"limit": 100}, headers=auth("op1@t.io")).json()["items"]}
    assert {"U1", "U4", "U9"} <= names


def test_bulk_upload_unsupported_format_and_permissions(client, world, auth):
    assert upload(client, auth("op1@t.io"), b"x", "staff.txt").status_code == 415
    assert upload(client, auth("vendor1@t.io"), csv_bytes([]), "s.csv").status_code == 403
    assert upload(client, kiosk_h(world), csv_bytes([]), "s.csv").status_code == 403


def test_bulk_upload_xlsx(client, world, auth):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["employee_code", "name", "contact_number", "station_code"])
    ws.append(["X1", "Excel One", "9000000011", "S1"])
    ws.append(["X2", "Excel Bad", "bad", "S1"])
    buf = io.BytesIO()
    wb.save(buf)
    r = upload(client, auth("op1@t.io"), buf.getvalue(), "staff.xlsx").json()
    assert (r["imported"], r["failed"]) == (1, 1)


def test_bulk_upload_logged(client, world, auth):
    upload(client, auth("op1@t.io"), csv_bytes(["U1,Good One,9000000001,S1,V1"]))
    assert len(actions("bulk_upload")) == 1 and len(actions("staff_create")) == 1


# ---------------------------------------------------------------- settings / geofence admin
def test_settings_validation_and_audit(client, world, auth):
    h = auth("central@t.io")
    assert client.put("/api/settings", json={"made_up": 1}, headers=h).status_code == 422
    assert client.put("/api/settings", json={"audit_response_window_minutes": 20}, headers=h).json()["audit_response_window_minutes"] == 20
    assert len(actions("settings_change")) == 1


def test_geofence_management_and_validation(client, world, auth):
    h = auth("central@t.io")
    sid = world.s1.id
    assert client.put(f"/api/stations/{sid}/geofence", json={"type": "circle", "center": [1, 2], "radius_m": -5}, headers=h).status_code == 422
    assert client.put(f"/api/stations/{sid}/geofence", json={"type": "polygon", "coordinates": [[0, 0], [1, 1]]}, headers=h).status_code == 422
    poly = {"type": "polygon", "coordinates": [[28.61, 77.37], [28.61, 77.39], [28.63, 77.39], [28.63, 77.37]]}
    assert client.put(f"/api/stations/{sid}/geofence", json=poly, headers=h).status_code == 200
    assert client.post(f"/api/stations/{sid}/geofence/check", json={"lat": 28.62, "lon": 77.38}, headers=h).json()["inside"] is True
    assert client.post(f"/api/stations/{sid}/geofence/check", json={"lat": 28.70, "lon": 77.38}, headers=h).json()["inside"] is False
    assert client.put(f"/api/stations/{sid}/geofence", json=poly, headers=auth("op1@t.io")).status_code == 403
    assert len(actions("geofence_change")) == 1


def test_device_registration_returns_key_once(client, world, auth):
    h = auth("central@t.io")
    r = client.post("/api/devices", json={"device_code": "K9", "station_id": str(world.s2.id), "kind": "kiosk"}, headers=h)
    assert r.status_code == 201 and r.json()["api_key"].startswith("dk_")
    assert "api_key" not in client.get("/api/devices", headers=h).text
    key = r.json()["api_key"]
    assert client.get("/api/stations", headers={"X-Device-Key": key}).status_code == 200
    client.post(f"/api/devices/{r.json()['id']}/disable", headers=h)
    assert client.get("/api/stations", headers={"X-Device-Key": key}).status_code == 401

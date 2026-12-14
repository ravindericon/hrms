import random
import uuid
from datetime import datetime, timedelta, timezone

from app import audit_service
from app.db import SessionLocal
from app.models import AuditAttendanceRequest, AuditLog, Notification
from tests.conftest import ago, emb, kiosk_h, noisy, punch


def trigger(client, auth, world, who="a1", email="op1@t.io"):
    r = client.post("/api/audit-attendance/trigger", json={"staff_id": str(world.staff[who].id), "reason": "spot check"}, headers=auth(email))
    assert r.status_code == 201, r.text
    return r.json()


def respond(client, world, audit_id, embedding, **kw):
    body = {"client_uuid": str(kw.pop("client_uuid", uuid.uuid4())), "face_embedding": embedding, **kw}
    return client.post(f"/api/audit-attendance/{audit_id}/respond", json=body, headers=kiosk_h(world))


def set_deadline(audit_id, **delta):
    with SessionLocal() as db:
        r = db.get(AuditAttendanceRequest, uuid.UUID(audit_id))
        r.triggered_at = datetime.now(timezone.utc) - timedelta(**delta) - timedelta(minutes=10)
        r.respond_by = datetime.now(timezone.utc) - timedelta(**delta)
        db.commit()


def test_trigger_creates_pending_request_and_notifications(client, world, auth):
    a = trigger(client, auth, world)
    assert a["response_status"] == "pending" and a["notified_at"]
    with SessionLocal() as db:
        assert {n.channel for n in db.query(Notification).all()} == {"push", "kiosk_buzzer"}
        assert db.query(AuditLog).filter(AuditLog.action == "audit_trigger").count() == 1
    pending = client.get("/api/audit-attendance/notifications/pending", headers=kiosk_h(world)).json()
    assert len(pending) == 2
    assert client.post(f"/api/audit-attendance/notifications/{pending[0]['id']}/ack", headers=kiosk_h(world)).status_code == 200


def test_cannot_trigger_twice_or_out_of_scope(client, world, auth):
    trigger(client, auth, world)
    assert client.post("/api/audit-attendance/trigger", json={"staff_id": str(world.staff["a1"].id)}, headers=auth("op1@t.io")).status_code == 409
    assert client.post("/api/audit-attendance/trigger", json={"staff_id": str(world.staff["c1"].id)}, headers=auth("op1@t.io")).status_code == 404


def test_verified_response(client, world, auth):
    a = trigger(client, auth, world)
    r = respond(client, world, a["id"], noisy(1)).json()
    assert r["response_status"] == "verified" and r["face_match_score"] > 0.95 and r["response_seconds"] is not None


def test_wrong_face_is_non_compliant(client, world, auth):
    a = trigger(client, auth, world)
    assert respond(client, world, a["id"], emb(55)).json()["response_status"] == "non_compliant"


def test_response_is_idempotent_and_final(client, world, auth):
    a = trigger(client, auth, world)
    cu = uuid.uuid4()
    assert respond(client, world, a["id"], emb(1), client_uuid=cu).json()["response_status"] == "verified"
    assert respond(client, world, a["id"], emb(1), client_uuid=cu).status_code == 200   # retry
    assert respond(client, world, a["id"], emb(1)).status_code == 409                      # different submission


def test_non_response_is_recorded_as_timed_out_not_null(client, world, auth):
    a = trigger(client, auth, world)
    set_deadline(a["id"], minutes=1)
    with SessionLocal() as db:
        assert audit_service.sweep_timeouts(db) == 1
        r = db.get(AuditAttendanceRequest, uuid.UUID(a["id"]))
        assert r.response_status == "timed_out" and r.responded_at is None
        assert db.query(AuditLog).filter(AuditLog.action == "audit_timeout").count() == 1
    assert client.post("/api/audit-attendance/trigger", json={"staff_id": str(world.staff["a1"].id)}, headers=auth("op1@t.io")).status_code == 201


def test_late_online_response_is_timed_out(client, world, auth):
    a = trigger(client, auth, world)
    set_deadline(a["id"], minutes=5)
    assert respond(client, world, a["id"], emb(1)).json()["response_status"] == "timed_out"


def test_genuine_offline_response_upgrades_timeout_within_grace(client, world, auth):
    a = trigger(client, auth, world)
    with SessionLocal() as db:
        captured = db.get(AuditAttendanceRequest, uuid.UUID(a["id"])).triggered_at + timedelta(minutes=2)
    set_deadline(a["id"], minutes=30)       # window closed 30 minutes ago; sweeper ran
    with SessionLocal() as db:
        audit_service.sweep_timeouts(db)
    # device was offline, captured the response 2 minutes after trigger (inside the window), syncs now
    with SessionLocal() as db:
        r = db.get(AuditAttendanceRequest, uuid.UUID(a["id"]))
        r.triggered_at = datetime.now(timezone.utc) - timedelta(minutes=40)
        captured = r.triggered_at + timedelta(minutes=2)
        db.commit()
    res = respond(client, world, a["id"], emb(1), captured_at=captured.isoformat(), is_offline=True).json()
    assert res["response_status"] == "verified" and res["responded_offline"] is True


def test_offline_response_captured_after_deadline_is_not_accepted(client, world, auth):
    a = trigger(client, auth, world)
    set_deadline(a["id"], minutes=30)
    with SessionLocal() as db:
        audit_service.sweep_timeouts(db)
    r = respond(client, world, a["id"], emb(1), captured_at=ago(minutes=1).isoformat(), is_offline=True)
    assert r.status_code == 409


def test_offline_response_beyond_grace_rejected(client, world, auth):
    a = trigger(client, auth, world)
    set_deadline(a["id"], hours=5)
    with SessionLocal() as db:
        audit_service.sweep_timeouts(db)
    r = respond(client, world, a["id"], emb(1), captured_at=ago(hours=5, minutes=5).isoformat(), is_offline=True)
    assert r.status_code == 409


def test_future_captured_at_rejected(client, world, auth):
    a = trigger(client, auth, world)
    r = respond(client, world, a["id"], emb(1), captured_at=(datetime.now(timezone.utc) + timedelta(hours=3)).isoformat())
    assert r.status_code == 422


def test_scheduler_samples_on_duty_staff_only(client, world):
    client.post("/api/attendance", json=punch(world, "a1", ptype="in"), headers=kiosk_h(world))
    # a2 punched in and out -> off duty
    client.post("/api/attendance", json=punch(world, "a2", ptype="in", at=ago(hours=2)), headers=kiosk_h(world))
    client.post("/api/attendance", json=punch(world, "a2", ptype="out", at=ago(hours=1)), headers=kiosk_h(world))
    with SessionLocal() as db:
        from app import settings_service
        settings_service.set_value(db, "audit_probability_per_tick", 1.0)
        db.commit()
        res = audit_service.run_scheduler_tick(db, random.Random(1))
        assert res["triggered"] == 1
        req = db.query(AuditAttendanceRequest).one()
        assert req.staff_id == world.staff["a1"].id and req.trigger_source == "scheduler"
        # min-gap + pending protection: second tick does nothing
        assert audit_service.run_scheduler_tick(db, random.Random(1))["triggered"] == 0


def test_scheduler_respects_disabled_flag(client, world, auth):
    client.post("/api/attendance", json=punch(world, "a1"), headers=kiosk_h(world))
    h = auth("super@t.io")
    client.put("/api/settings", json={"audit_probability_per_tick": 1.0}, headers=h)
    client.put(f"/api/stations/{world.s1.id}/settings", json={"audit_enabled": False}, headers=h)
    with SessionLocal() as db:
        assert audit_service.run_scheduler_tick(db)["triggered"] == 0


def test_list_scoped(client, world, auth):
    trigger(client, auth, world, "a1")
    assert client.get("/api/audit-attendance", headers=auth("op1@t.io")).json()["total"] == 1
    assert client.get("/api/audit-attendance", headers=auth("op3@t.io")).json()["total"] == 0
    assert client.get("/api/audit-attendance", headers=auth("vendor1@t.io")).status_code == 403

import uuid
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import text

from app.db import SessionLocal
from app.models import AttendanceEvent, Staff
from tests.conftest import ago, emb, kiosk_h, mobile_h, noisy, punch

INSIDE = {"gps_lat": 28.6201, "gps_lon": 77.3801, "gps_accuracy_m": 10}
OUTSIDE = {"gps_lat": 28.70, "gps_lon": 77.50, "gps_accuracy_m": 10}


def count_events() -> int:
    with SessionLocal() as db:
        return db.query(AttendanceEvent).count()


def test_kiosk_punch_accepted_and_scored_server_side(client, world):
    r = client.post("/api/attendance", json=punch(world, embedding=noisy(1)), headers=kiosk_h(world))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "accepted" and body["face_match_passed"] and body["face_match_score"] > 0.95
    with SessionLocal() as db:
        e = db.query(AttendanceEvent).one()
        assert e.device_id == "KIOSK-S1" and e.capture_method == "kiosk" 
        from datetime import timezone
        utc_naive = e.captured_at_utc.astimezone(timezone.utc).replace(tzinfo=None)
        assert (e.captured_at_local - utc_naive).total_seconds() == 19800  # IST = UTC+5:30


def test_client_claimed_score_is_ignored(client, world):
    """A modified client claiming a perfect score with the wrong face is still rejected; both scores stored."""
    r = client.post("/api/attendance", json=punch(world, embedding=emb(777), client_face_match_score=0.999), headers=kiosk_h(world))
    assert r.json()["status"] == "rejected" and r.json()["reject_reason"] == "face_mismatch"
    with SessionLocal() as db:
        e = db.query(AttendanceEvent).one()
        assert e.client_face_match_score == 0.999 and e.face_match_score < 0.5 and not e.face_match_passed


def test_other_staffs_face_does_not_pass(client, world):
    r = client.post("/api/attendance", json=punch(world, "a1", embedding=emb(2)), headers=kiosk_h(world))  # a2's face for a1
    assert r.json()["status"] == "rejected"


def test_duplicate_client_uuid_is_silently_deduplicated(client, world):
    cu = uuid.uuid4()
    first = client.post("/api/attendance", json=punch(world, client_uuid=cu), headers=kiosk_h(world))
    for _ in range(3):
        again = client.post("/api/attendance", json=punch(world, client_uuid=cu), headers=kiosk_h(world))
        assert again.status_code == 200 and again.json()["duplicate"] is True
        assert again.json()["event_id"] == first.json()["event_id"]
    assert count_events() == 1


def test_concurrent_retries_create_single_event(client, world):
    cu = uuid.uuid4()
    body = punch(world, client_uuid=cu)
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(lambda _: client.post("/api/attendance", json=body, headers=kiosk_h(world)).status_code, range(8)))
    assert set(res) == {200}
    assert count_events() == 1


def test_offline_batch_sync_is_idempotent_and_partial_failures_do_not_abort(client, world):
    good = [punch(world, ptype="in", at=ago(hours=5), is_offline_captured=True),
            punch(world, ptype="out", at=ago(hours=1), is_offline_captured=True)]
    bad_station = punch(world)
    bad_station["station_id"] = str(uuid.uuid4())
    payload = {"events": good + [bad_station]}
    r1 = client.post("/api/attendance/sync", json=payload, headers=kiosk_h(world)).json()
    assert (r1["accepted"], r1["errors"], r1["duplicates"]) == (2, 1, 0)
    r2 = client.post("/api/attendance/sync", json=payload, headers=kiosk_h(world)).json()
    assert (r2["accepted"], r2["errors"], r2["duplicates"]) == (0, 1, 2)
    assert count_events() == 2
    with SessionLocal() as db:
        assert all(e.is_offline_captured and e.synced_at for e in db.query(AttendanceEvent).all())
        assert min(e.captured_at_utc for e in db.query(AttendanceEvent).all()).timestamp() < ago(hours=4).timestamp()


def test_mobile_inside_fence_accepted(client, world):
    r = client.post("/api/attendance", json=punch(world, method="mobile", **INSIDE), headers=mobile_h(world)).json()
    assert r["status"] == "accepted" and r["geo_fence_result"] is True


def test_mobile_outside_fence_rejected_by_server(client, world):
    r = client.post("/api/attendance", json=punch(world, method="mobile", **OUTSIDE), headers=mobile_h(world)).json()
    assert r["status"] == "rejected" and r["reject_reason"] == "outside_geofence" and r["geo_fence_result"] is False


def test_mobile_without_gps_cannot_bypass_fence(client, world):
    r = client.post("/api/attendance", json=punch(world, method="mobile"), headers=mobile_h(world)).json()
    assert r["status"] == "rejected" and r["reject_reason"] == "gps_missing"


def test_poor_gps_accuracy_rejected(client, world):
    r = client.post("/api/attendance", json=punch(world, method="mobile", **{**INSIDE, "gps_accuracy_m": 900}), headers=mobile_h(world)).json()
    assert r["status"] == "rejected" and r["reject_reason"] == "gps_accuracy_poor"


def test_station_without_fence_rejects_mobile(client, world):
    with SessionLocal() as db:
        from app.models import Station
        db.get(Station, world.s1.id).geo_fence = None
        db.commit()
    r = client.post("/api/attendance", json=punch(world, method="mobile", **INSIDE), headers=mobile_h(world)).json()
    assert r["status"] == "rejected"


def test_device_kind_cannot_submit_other_method(client, world):
    r = client.post("/api/attendance", json=punch(world, method="mobile", **INSIDE), headers=kiosk_h(world))
    assert r.status_code == 403


def test_device_cannot_punch_staff_of_another_station(client, world):
    r = client.post("/api/attendance", json=punch(world, "c1"), headers=kiosk_h(world))
    assert r.status_code == 404


def test_blacklisted_staff_punch_is_recorded_as_rejected(client, world):
    with SessionLocal() as db:
        db.get(Staff, world.staff["a1"].id).status = "blacklisted"
        db.commit()
    r = client.post("/api/attendance", json=punch(world), headers=kiosk_h(world)).json()
    assert r["status"] == "rejected" and r["reject_reason"] == "staff_blacklisted"
    assert count_events() == 1  # rejected events are kept, never silently lost


def test_future_timestamp_rejected(client, world):
    from datetime import datetime, timedelta, timezone
    r = client.post("/api/attendance", json=punch(world, at=datetime.now(timezone.utc) + timedelta(hours=2)), headers=kiosk_h(world))
    assert r.status_code == 422


def test_naive_timestamp_rejected(client, world):
    b = punch(world)
    b["captured_at"] = "2026-01-01T10:00:00"
    assert client.post("/api/attendance", json=b, headers=kiosk_h(world)).status_code == 422


def test_bad_embedding_dimensions(client, world):
    assert client.post("/api/attendance", json=punch(world, embedding=[0.1, 0.2]), headers=kiosk_h(world)).status_code == 422


def test_no_template_rejected(client, world):
    with SessionLocal() as db:
        db.execute(text("DELETE FROM biometric.face_templates"))
        db.commit()
    r = client.post("/api/attendance", json=punch(world), headers=kiosk_h(world)).json()
    assert r["reject_reason"] == "no_face_template"


def test_station_threshold_override(client, world, auth):
    h = auth("super@t.io")
    assert client.put(f"/api/stations/{world.s1.id}/settings", json={"face_match_threshold": 0.9999}, headers=h).status_code == 200
    r = client.post("/api/attendance", json=punch(world, embedding=noisy(1, 0.3)), headers=kiosk_h(world)).json()
    assert r["status"] == "rejected"


def test_shift_resolution_from_time(client, world):
    from datetime import datetime, timezone
    # 09:30 IST = 04:00 UTC -> Morning shift window at station S1 (no assignment needed)
    r = client.post("/api/attendance", json=punch(world, at=datetime(2026, 3, 2, 4, 0, tzinfo=timezone.utc)), headers=kiosk_h(world)).json()
    assert r["status"] == "accepted" and r["shift_id"]
    with SessionLocal() as db:
        from app.models import Shift
        assert db.get(Shift, uuid.UUID(r["shift_id"])).name == "Morning"


def test_attendance_requires_auth(client, world):
    assert client.post("/api/attendance", json=punch(world)).status_code == 401
    assert client.post("/api/attendance", json=punch(world), headers={"X-Device-Key": "dk_bogus"}).status_code == 401

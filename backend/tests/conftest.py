import os

os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://hrms:hrms_dev_pw@localhost:5432/hrms_test")
os.environ["ALEMBIC_URL"] = os.environ["DATABASE_URL"]
os.environ["SEED_DEMO"] = "false"
os.environ["RUN_SCHEDULER"] = "false"
os.environ["BCRYPT_ROUNDS"] = "4"

import uuid  # noqa: E402
from dataclasses import dataclass  # noqa: E402
from datetime import datetime, timedelta, timezone  # noqa: E402

import numpy as np  # noqa: E402
import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app import biometric, seed  # noqa: E402
from app.db import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import ControlRoom, Device, Region, Shift, Staff, StaffDocument, Station, User, Vendor  # noqa: E402
from app.security import hash_password, new_device_key  # noqa: E402

PW = "Passw0rd!"


@pytest.fixture(scope="session", autouse=True)
def migrated():
    with engine.begin() as c:
        c.execute(text("DROP SCHEMA IF EXISTS public CASCADE; DROP SCHEMA IF EXISTS biometric CASCADE; CREATE SCHEMA public"))
    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(os.path.dirname(__file__), "..", "alembic"))
    command.upgrade(cfg, "head")  # tests exercise the real migrations
    yield


def emb(seed_: int, dims: int = 128) -> list[float]:
    return np.random.default_rng(seed_).normal(size=dims).tolist()


def noisy(seed_: int, noise: float = 0.05, dims: int = 128) -> list[float]:
    base = np.random.default_rng(seed_).normal(size=dims)
    return (base + np.random.default_rng(999).normal(size=dims) * noise).tolist()


@dataclass
class World:
    region_a: Region
    region_b: Region
    s1: Station
    s2: Station
    s3: Station
    cr1: ControlRoom
    cr2: ControlRoom
    v1: Vendor
    v2: Vendor
    staff: dict  # name -> Staff
    kiosk_key: str
    mobile_key: str
    kiosk: Device
    mobile: Device


@pytest.fixture()
def world() -> World:
    with engine.begin() as c:
        c.execute(text("TRUNCATE biometric.face_templates, attendance_events, audit_attendance_requests, notifications, "
                       "shift_assignments, nozzle_allotments, roster_policies, shifts, leave_requests, muster_roll_entries, "
                       "staff_documents, bulk_upload_batches, audit_logs, devices, system_settings, staff, users, stations, "
                       "vendors, control_rooms, regions, staff_field_defs, compliance_alerts, job_runs, roles CASCADE"))
    with SessionLocal() as db:
        seed.seed_roles(db, include_legacy=True)
        za, zb = Region(code="ZA", name="Region A"), Region(code="ZB", name="Region B")
        db.add_all([za, zb])
        db.flush()
        fence = lambda lat, lon: {"type": "circle", "center": [lat, lon], "radius_m": 150}  # noqa: E731
        cr1 = ControlRoom(code="CR1", name="Control Room 1", region_id=za.id)
        cr2 = ControlRoom(code="CR2", name="Control Room 2", region_id=zb.id)
        db.add_all([cr1, cr2])
        db.flush()
        s1 = Station(code="S1", name="Station 1", region_id=za.id, control_room_id=cr1.id, geo_fence=fence(28.62, 77.38))
        s2 = Station(code="S2", name="Station 2", region_id=za.id, control_room_id=cr1.id, geo_fence=fence(28.45, 77.02))
        s3 = Station(code="S3", name="Station 3", region_id=zb.id, control_room_id=cr2.id, geo_fence=fence(19.11, 72.86))
        v1, v2 = Vendor(code="V1", name="Vendor 1"), Vendor(code="V2", name="Vendor 2")
        db.add_all([s1, s2, s3, v1, v2])
        db.flush()
        mk = lambda email, role, **kw: db.add(User(email=email, name=email.split("@")[0], role=role, password_hash=hash_password(PW), **kw))  # noqa: E731
        mk("super@t.io", "super_admin")
        mk("admin@t.io", "admin")
        mk("central@t.io", "central_admin")
        mk("amo@t.io", "amo")
        mk("cr1@t.io", "control_room", scope_control_room_ids=[str(cr1.id)])
        mk("cr2@t.io", "control_room", scope_control_room_ids=[str(cr2.id)])
        db.flush()
        amo = db.query(User).filter(User.email == "amo@t.io").one()
        s1.amo_user_id = s2.amo_user_id = amo.id           # AMO is mapped to S1 and S2 only (not S3)
        mk("op1@t.io", "station_operator", scope_station_ids=[str(s1.id)])
        mk("op3@t.io", "station_operator", scope_station_ids=[str(s3.id)])
        mk("vendor1@t.io", "vendor", vendor_id=v1.id)
        staff = {}
        spec = [("a1", s1, v1, 1), ("a2", s1, v2, 2), ("b1", s2, v1, 3), ("c1", s3, v2, 4)]
        for name, st, v, seed_ in spec:
            s = Staff(employee_code=name.upper(), name=name, contact_number="9999999999", station_id=st.id, vendor_id=v.id, status="active")
            db.add(s)
            db.flush()
            biometric.enroll(db, s, emb(seed_), 128)
            db.add(StaffDocument(staff_id=s.id, doc_type="aadhaar", status="verified"))
            staff[name] = s
        kk, kh = new_device_key()
        mk_, mh = new_device_key()
        kiosk = Device(device_code="KIOSK-S1", station_id=s1.id, kind="kiosk", api_key_hash=kh)
        mobile = Device(device_code="MOB-S1", station_id=s1.id, kind="mobile", api_key_hash=mh)
        db.add_all([kiosk, mobile])
        db.add_all([Shift(station_id=s1.id, name="Morning", start_time="06:00", end_time="14:00"),
                    Shift(station_id=s1.id, name="Night", start_time="22:00", end_time="06:00")])
        db.commit()
        for o in (za, zb, cr1, cr2, s1, s2, s3, v1, v2, kiosk, mobile, *staff.values()):
            db.refresh(o)
        return World(za, zb, s1, s2, s3, cr1, cr2, v1, v2, staff, kk, mk_, kiosk, mobile)


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture()
def auth(client, world):
    def _auth(email: str) -> dict:
        r = client.post("/api/auth/login", json={"email": email, "password": PW})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['token']}"}
    return _auth


def punch(world: World, who: str = "a1", *, method="kiosk", embedding=None, client_uuid=None, ptype="in", at=None, **extra) -> dict:
    s = world.staff[who]
    return {"client_uuid": str(client_uuid or uuid.uuid4()), "staff_id": str(s.id), "station_id": str(s.station_id),
            "punch_type": ptype, "capture_method": method, "captured_at": (at or datetime.now(timezone.utc)).isoformat(),
            "face_embedding": embedding if embedding is not None else emb({"a1": 1, "a2": 2, "b1": 3, "c1": 4}[who]), **extra}


def kiosk_h(w: World) -> dict:
    return {"X-Device-Key": w.kiosk_key}


def mobile_h(w: World) -> dict:
    return {"X-Device-Key": w.mobile_key}


NOW = lambda: datetime.now(timezone.utc)  # noqa: E731
ago = lambda **kw: datetime.now(timezone.utc) - timedelta(**kw)  # noqa: E731

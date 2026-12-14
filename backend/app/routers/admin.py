"""Master data & configuration: roles, regions, stations (+geo-fence), vendors, devices, users, settings."""
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import geo, settings_service
from app.audit import write_log
from app.db import get_db
from app.deps import Principal, get_principal, require, require_user
from app.models import ControlRoom, Device, Role, Staff, StaffFieldDef, Station, User, Vendor, Region
from app.staff_fields import TYPES as FIELD_TYPES
from app.rbac import CAPABILITIES
from app.security import hash_password, new_device_key

router = APIRouter(prefix="/api", tags=["admin"])


def _conflict(db: Session, msg: str):
    db.rollback()
    raise HTTPException(409, msg)


# ---------------------------------------------------------------- roles
class RoleIn(BaseModel):
    name: str = Field(pattern=r"^[a-z][a-z0-9_]{1,62}$")
    label: str
    scope_level: str = Field(pattern="^(station|control_room|amo|region|vendor|global)$")
    capabilities: list[str]
    protected: bool = False


def _check_caps(caps: list[str]):
    bad = [c for c in caps if c not in CAPABILITIES]
    if bad:
        raise HTTPException(422, f"Unknown capabilities: {bad}")


@router.get("/meta/capabilities")
def capabilities(_: Principal = Depends(get_principal)):
    return CAPABILITIES


@router.get("/roles")
def list_roles(db: Session = Depends(get_db), p: Principal = Depends(require_user())):
    if not (p.can("roles.manage") or p.can("users.manage")):
        raise HTTPException(403, "Missing capability: users.manage")
    return [{"name": r.name, "label": r.label, "scope_level": r.scope_level, "capabilities": r.capabilities, "protected": r.protected}
            for r in db.query(Role).order_by(Role.name).all()]


@router.post("/roles", status_code=201)
def create_role(body: RoleIn, db: Session = Depends(get_db), p: Principal = Depends(require_user("roles.manage"))):
    _check_caps(body.capabilities)
    if body.protected and not p.can("roles.protected"):
        raise HTTPException(403, "Only Super Admin can create protected roles")
    if db.get(Role, body.name):
        raise HTTPException(409, "Role already exists")
    db.add(Role(**body.model_dump()))
    write_log(db, p.actor, "role_change", "Role", body.name, reason="created", detail=body.model_dump())
    db.commit()
    return {"name": body.name}


@router.put("/roles/{name}")
def update_role(name: str, body: RoleIn, db: Session = Depends(get_db), p: Principal = Depends(require_user("roles.manage"))):
    role = db.get(Role, name)
    if not role:
        raise HTTPException(404, "Role not found")
    _check_caps(body.capabilities)
    if (role.protected or body.protected) and not p.can("roles.protected"):
        raise HTTPException(403, "Only Super Admin can edit protected roles")
    before = {"capabilities": role.capabilities, "scope_level": role.scope_level, "protected": role.protected}
    if name == p.user.role and "roles.manage" not in body.capabilities:
        raise HTTPException(409, "You cannot remove roles.manage from your own role")
    role.label, role.scope_level, role.capabilities, role.protected = body.label, body.scope_level, body.capabilities, body.protected
    write_log(db, p.actor, "role_change", "Role", name, reason="updated", detail={"before": before, "after": body.model_dump()})
    db.commit()
    return {"name": name}


@router.delete("/roles/{name}")
def delete_role(name: str, db: Session = Depends(get_db), p: Principal = Depends(require_user("roles.manage"))):
    role = db.get(Role, name)
    if not role:
        raise HTTPException(404, "Role not found")
    if role.protected and not p.can("roles.protected"):
        raise HTTPException(403, "Only Super Admin can delete protected roles")
    if db.query(User).filter(User.role == name).count():
        raise HTTPException(409, "Role is assigned to users")
    db.delete(role)
    write_log(db, p.actor, "role_change", "Role", name, reason="deleted")
    db.commit()
    return {"deleted": name}


# ---------------------------------------------------------------- regions
class RegionIn(BaseModel):
    code: str
    name: str
    support_contact: str | None = None


def _region(z: Region) -> dict:
    return {"id": str(z.id), "code": z.code, "name": z.name, "support_contact": z.support_contact}


@router.get("/regions")
def list_regions(db: Session = Depends(get_db), p: Principal = Depends(get_principal)):
    q = db.query(Region).order_by(Region.name)
    if not p.scope.is_global:
        region_ids = {s.region_id for s in db.query(Station).filter(Station.id.in_(p.scope.station_ids or [uuid.UUID(int=0)])).all()}
        q = q.filter(Region.id.in_(region_ids or [uuid.UUID(int=0)]))
    return [_region(z) for z in q.all()]


@router.post("/regions", status_code=201)
def create_region(body: RegionIn, db: Session = Depends(get_db), p: Principal = Depends(require_user("regions.manage"))):
    z = Region(**body.model_dump())
    db.add(z)
    try:
        db.flush()
    except IntegrityError:
        _conflict(db, "Region code already exists")
    write_log(db, p.actor, "region_create", "Region", z.id, reason=body.name)
    db.commit()
    return _region(z)


@router.put("/regions/{region_id}")
def update_region(region_id: uuid.UUID, body: RegionIn, db: Session = Depends(get_db), p: Principal = Depends(require_user("regions.manage"))):
    z = db.get(Region, region_id)
    if not z:
        raise HTTPException(404, "Region not found")
    for k, v in body.model_dump().items():
        setattr(z, k, v)
    write_log(db, p.actor, "region_update", "Region", z.id, reason=body.name)
    try:
        db.commit()
    except IntegrityError:
        _conflict(db, "Region code already exists")
    return _region(z)


# ---------------------------------------------------------------- stations
class StationIn(BaseModel):
    code: str
    name: str
    region_id: uuid.UUID
    control_room_id: uuid.UUID | None = None
    amo_user_id: uuid.UUID | None = None
    address: str = ""
    timezone: str = "Asia/Kolkata"
    status: str = Field(default="active", pattern="^(active|inactive)$")
    geo_fence: dict | None = None


def _station(s: Station) -> dict:
    return {"id": str(s.id), "code": s.code, "name": s.name, "region_id": str(s.region_id), "control_room_id": str(s.control_room_id) if s.control_room_id else None,
            "amo_user_id": str(s.amo_user_id) if s.amo_user_id else None, "address": s.address, "timezone": s.timezone,
            "status": s.status, "geo_fence": s.geo_fence, "settings": s.settings or {}}


def _validate_links(db: Session, body: "StationIn"):
    """Hierarchy integrity: control room must sit in the station region; AMO must hold an AMO-scope role."""
    if body.control_room_id:
        cr = db.get(ControlRoom, body.control_room_id)
        if not cr:
            raise HTTPException(404, "Invalid control_room_id")
        if cr.region_id != body.region_id:
            raise HTTPException(422, "Control room belongs to a different region")
    if body.amo_user_id:
        u = db.get(User, body.amo_user_id)
        if not u or u.status != "active" or u.role_obj.scope_level != "amo":
            raise HTTPException(422, "amo_user_id must be an active user whose role has scope level 'amo'")


def _validate_tz(tz: str):
    from zoneinfo import ZoneInfo
    try:
        ZoneInfo(tz)
    except Exception:
        raise HTTPException(422, f"Unknown timezone {tz}")


@router.get("/stations")
def list_stations(db: Session = Depends(get_db), p: Principal = Depends(get_principal)):
    q = db.query(Station).order_by(Station.name)
    f = p.scope.station_filter(Station.id)
    if f is not None:
        q = q.filter(f)
    if p.scope.vendor_id:  # vendors only see stations where they have staff
        q = q.filter(Station.id.in_(db.query(Staff.station_id).filter(Staff.vendor_id == p.scope.vendor_id)))
    return [_station(s) for s in q.all()]


@router.post("/stations", status_code=201)
def create_station(body: StationIn, db: Session = Depends(get_db), p: Principal = Depends(require_user("stations.manage"))):
    if not db.get(Region, body.region_id):
        raise HTTPException(404, "Invalid region_id")
    _validate_tz(body.timezone)
    _validate_links(db, body)
    if body.geo_fence:
        _fence(body.geo_fence)
        if not p.can("geofence.manage"):
            raise HTTPException(403, "Missing capability: geofence.manage")
    s = Station(**body.model_dump())
    db.add(s)
    try:
        db.flush()
    except IntegrityError:
        _conflict(db, "Station code already exists")
    write_log(db, p.actor, "station_create", "Station", s.id, s.id, s.name)
    db.commit()
    return _station(s)


@router.put("/stations/{station_id}")
def update_station(station_id: uuid.UUID, body: StationIn, db: Session = Depends(get_db),
                   p: Principal = Depends(require_user("stations.manage"))):
    s = db.get(Station, station_id)
    if not s:
        raise HTTPException(404, "Station not found")
    if not db.get(Region, body.region_id):
        raise HTTPException(404, "Invalid region_id")
    _validate_tz(body.timezone)
    _validate_links(db, body)
    data = body.model_dump(exclude={"geo_fence"})
    for k, v in data.items():
        setattr(s, k, v)
    write_log(db, p.actor, "station_update", "Station", s.id, s.id, s.name)
    try:
        db.commit()
    except IntegrityError:
        _conflict(db, "Station code already exists")
    return _station(s)


def _fence(fence: dict):
    try:
        geo.validate_fence_shape(fence)
    except (ValueError, KeyError, TypeError) as e:
        raise HTTPException(422, str(e))


@router.put("/stations/{station_id}/geofence")
def set_geofence(station_id: uuid.UUID, fence: dict, db: Session = Depends(get_db),
                 p: Principal = Depends(require_user("geofence.manage"))):
    s = db.get(Station, station_id)
    if not s:
        raise HTTPException(404, "Station not found")
    _fence(fence)
    old = s.geo_fence
    s.geo_fence = fence
    write_log(db, p.actor, "geofence_change", "Station", s.id, s.id, detail={"before": old, "after": fence})
    db.commit()
    return _station(s)


class GeoCheckIn(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


@router.post("/stations/{station_id}/geofence/check")
def check_geofence(station_id: uuid.UUID, body: GeoCheckIn, db: Session = Depends(get_db), p: Principal = Depends(get_principal)):
    """UX helper (and what the Phase 2 apps cache). Attendance ingestion re-validates independently."""
    s = db.get(Station, station_id)
    if not s or not p.scope.allows_station(s.id):
        raise HTTPException(404, "Invalid station_id")
    inside, dist = geo.check_fence(s, body.lat, body.lon)
    return {"inside": inside, "distance_to_center_m": dist}


@router.put("/stations/{station_id}/settings")
def set_station_settings(station_id: uuid.UUID, overrides: dict[str, Any], db: Session = Depends(get_db),
                         p: Principal = Depends(require_user("settings.manage"))):
    s = db.get(Station, station_id)
    if not s:
        raise HTTPException(404, "Station not found")
    bad = [k for k in overrides if k not in settings_service.DEFAULTS]
    if bad:
        raise HTTPException(422, f"Unknown settings: {bad}")
    for k, v in overrides.items():
        try:  # same type rules as system settings
            settings_service.set_value(db, k, v)
        except ValueError as e:
            db.rollback()
            raise HTTPException(422, str(e))
    db.rollback()  # validation only: station overrides are stored on the station row, not in system_settings
    s = db.get(Station, station_id)
    s.settings = overrides
    write_log(db, p.actor, "settings_change", "Station", s.id, s.id, detail=overrides)
    db.commit()
    return _station(s)


# ---------------------------------------------------------------- control rooms
class ControlRoomIn(BaseModel):
    code: str
    name: str
    region_id: uuid.UUID
    status: str = Field(default="active", pattern="^(active|inactive)$")


def _cr(c: ControlRoom) -> dict:
    return {"id": str(c.id), "code": c.code, "name": c.name, "region_id": str(c.region_id), "status": c.status}


@router.get("/control-rooms")
def list_control_rooms(db: Session = Depends(get_db), p: Principal = Depends(get_principal)):
    q = db.query(ControlRoom).order_by(ControlRoom.name)
    if not p.scope.is_global:
        ids = {s.control_room_id for s in db.query(Station).filter(Station.id.in_(p.scope.station_ids or [uuid.UUID(int=0)])).all()}
        q = q.filter(ControlRoom.id.in_([i for i in ids if i] or [uuid.UUID(int=0)]))
    return [_cr(c) for c in q.all()]


@router.post("/control-rooms", status_code=201)
def create_control_room(body: ControlRoomIn, db: Session = Depends(get_db), p: Principal = Depends(require_user("control_rooms.manage"))):
    if not db.get(Region, body.region_id):
        raise HTTPException(404, "Invalid region_id")
    c = ControlRoom(**body.model_dump())
    db.add(c)
    try:
        db.flush()
    except IntegrityError:
        _conflict(db, "Control room code already exists")
    write_log(db, p.actor, "control_room_create", "ControlRoom", c.id, reason=c.name)
    db.commit()
    return _cr(c)


@router.put("/control-rooms/{cr_id}")
def update_control_room(cr_id: uuid.UUID, body: ControlRoomIn, db: Session = Depends(get_db),
                        p: Principal = Depends(require_user("control_rooms.manage"))):
    c = db.get(ControlRoom, cr_id)
    if not c:
        raise HTTPException(404, "Control room not found")
    if body.region_id != c.region_id and db.query(Station).filter(Station.control_room_id == c.id).count():
        raise HTTPException(409, "Move or unlink this control room's stations before changing its region")
    for k, v in body.model_dump().items():
        setattr(c, k, v)
    write_log(db, p.actor, "control_room_update", "ControlRoom", c.id, reason=c.name)
    try:
        db.commit()
    except IntegrityError:
        _conflict(db, "Control room code already exists")
    return _cr(c)


class CRUserIn(BaseModel):
    email: str
    name: str
    password: str = Field(min_length=8)
    role: str = "control_room"


def _cr_users(db: Session, cr_id: uuid.UUID) -> list[User]:
    sid = str(cr_id)
    return [u for u in db.query(User).join(Role, Role.name == User.role).filter(Role.scope_level == "control_room").order_by(User.name).all()
            if sid in (u.scope_control_room_ids or [])]


@router.get("/control-rooms/{cr_id}/users")
def control_room_users(cr_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_user("control_rooms.manage"))):
    if not db.get(ControlRoom, cr_id):
        raise HTTPException(404, "Control room not found")
    return [_user(u) for u in _cr_users(db, cr_id)]


@router.post("/control-rooms/{cr_id}/users", status_code=201)
def add_control_room_user(cr_id: uuid.UUID, body: CRUserIn, db: Session = Depends(get_db),
                          p: Principal = Depends(require_user("control_rooms.manage"))):
    """Create a login that belongs to this control room (sees only the control room's stations)."""
    cr = db.get(ControlRoom, cr_id)
    if not cr:
        raise HTTPException(404, "Control room not found")
    role = db.get(Role, body.role)
    if not role or role.scope_level != "control_room":
        raise HTTPException(422, "role must be a role with scope level 'control_room'")
    _guard_protected(db, p, body.role)
    u = User(email=body.email.strip().lower(), name=body.name, password_hash=hash_password(body.password), role=body.role,
             scope_control_room_ids=[str(cr.id)])
    db.add(u)
    try:
        db.flush()
    except IntegrityError:
        _conflict(db, "Email already exists")
    write_log(db, p.actor, "user_create", "User", u.id, reason=f"control room {cr.code}")
    db.commit()
    return _user(u)


# ---------------------------------------------------------------- configurable staff fields
class FieldIn(BaseModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]{1,47}$")
    label: str = Field(min_length=1, max_length=96)
    field_type: str = "text"
    required: bool = False
    options: list[str] = []
    show_in_list: bool = False
    sort_order: int = 100
    active: bool = True


RESERVED = {"employee_code", "name", "contact_number", "station_code", "station_id", "vendor_code", "vendor_id", "status", "id"}


def _fd(f: StaffFieldDef) -> dict:
    return {"key": f.key, "label": f.label, "field_type": f.field_type, "required": f.required, "options": f.options or [],
            "show_in_list": f.show_in_list, "sort_order": f.sort_order, "active": f.active}


def _check_field(body: FieldIn):
    if body.field_type not in FIELD_TYPES:
        raise HTTPException(422, f"field_type must be one of {', '.join(FIELD_TYPES)}")
    if body.field_type == "select" and not [o for o in body.options if o.strip()]:
        raise HTTPException(422, "A select field needs at least one option")


@router.get("/staff-fields")
def list_staff_fields(include_inactive: bool = False, db: Session = Depends(get_db), p: Principal = Depends(get_principal)):
    q = db.query(StaffFieldDef).order_by(StaffFieldDef.sort_order, StaffFieldDef.key)
    if not (include_inactive and p.can("staff_fields.manage")):
        q = q.filter(StaffFieldDef.active.is_(True))
    return [_fd(f) for f in q.all()]


@router.post("/staff-fields", status_code=201)
def add_staff_field(body: FieldIn, db: Session = Depends(get_db), p: Principal = Depends(require_user("staff_fields.manage"))):
    _check_field(body)
    if body.key in RESERVED:
        raise HTTPException(422, f"'{body.key}' is a built-in field")
    if db.get(StaffFieldDef, body.key):
        raise HTTPException(409, "A field with this key already exists (it may be archived - re-activate it instead)")
    f = StaffFieldDef(**body.model_dump())
    db.add(f)
    write_log(db, p.actor, "staff_field_add", "StaffFieldDef", body.key, detail=body.model_dump())
    db.commit()
    return _fd(f)


@router.put("/staff-fields/{key}")
def update_staff_field(key: str, body: FieldIn, db: Session = Depends(get_db), p: Principal = Depends(require_user("staff_fields.manage"))):
    f = db.get(StaffFieldDef, key)
    if not f:
        raise HTTPException(404, "Field not found")
    if body.key != key:
        raise HTTPException(422, "key cannot be changed")
    if body.field_type != f.field_type:
        raise HTTPException(409, "field_type cannot be changed; archive this field and add a new one")
    _check_field(body)
    before = _fd(f)
    for k, v in body.model_dump().items():
        setattr(f, k, v)
    write_log(db, p.actor, "staff_field_update", "StaffFieldDef", key, detail={"before": before, "after": _fd(f)})
    db.commit()
    return _fd(f)


@router.delete("/staff-fields/{key}")
def remove_staff_field(key: str, purge: bool = False, db: Session = Depends(get_db),
                       p: Principal = Depends(require_user("staff_fields.manage"))):
    """Default: archive (hidden, values kept, can be re-activated). purge=true also erases the stored values."""
    f = db.get(StaffFieldDef, key)
    if not f:
        raise HTTPException(404, "Field not found")
    purged = 0
    if purge:
        for s in db.query(Staff).filter(Staff.custom_fields.has_key(key)).all():
            data = dict(s.custom_fields)
            data.pop(key, None)
            s.custom_fields = data
            purged += 1
        db.delete(f)
    else:
        f.active = False
    write_log(db, p.actor, "staff_field_purge" if purge else "staff_field_archive", "StaffFieldDef", key, detail={"values_removed": purged})
    db.commit()
    return {"key": key, "purged": purge, "values_removed": purged}


# ---------------------------------------------------------------- vendors
class VendorIn(BaseModel):
    code: str
    name: str
    status: str = Field(default="active", pattern="^(active|inactive)$")


@router.get("/vendors")
def list_vendors(db: Session = Depends(get_db), p: Principal = Depends(get_principal)):
    q = db.query(Vendor).order_by(Vendor.name)
    if p.scope.vendor_id:
        q = q.filter(Vendor.id == p.scope.vendor_id)
    return [{"id": str(v.id), "code": v.code, "name": v.name, "status": v.status} for v in q.all()]


@router.post("/vendors", status_code=201)
def create_vendor(body: VendorIn, db: Session = Depends(get_db), p: Principal = Depends(require_user("vendors.manage"))):
    v = Vendor(**body.model_dump())
    db.add(v)
    try:
        db.flush()
    except IntegrityError:
        _conflict(db, "Vendor code already exists")
    write_log(db, p.actor, "vendor_create", "Vendor", v.id, reason=v.name)
    db.commit()
    return {"id": str(v.id), "code": v.code, "name": v.name, "status": v.status}


# ---------------------------------------------------------------- devices
class DeviceIn(BaseModel):
    device_code: str
    station_id: uuid.UUID
    kind: str = Field(pattern="^(kiosk|mobile)$")


@router.get("/devices")
def list_devices(db: Session = Depends(get_db), p: Principal = Depends(require_user("devices.manage"))):
    q = db.query(Device).order_by(Device.device_code)
    f = p.scope.station_filter(Device.station_id)
    if f is not None:
        q = q.filter(f)
    return [{"id": str(d.id), "device_code": d.device_code, "station_id": str(d.station_id), "kind": d.kind, "status": d.status,
             "last_seen_at": d.last_seen_at} for d in q.all()]


@router.post("/devices", status_code=201)
def register_device(body: DeviceIn, db: Session = Depends(get_db), p: Principal = Depends(require_user("devices.manage"))):
    p.scope.require_station(body.station_id)
    if not db.get(Station, body.station_id):
        raise HTTPException(404, "Invalid station_id")
    key, key_hash = new_device_key()
    d = Device(device_code=body.device_code, station_id=body.station_id, kind=body.kind, api_key_hash=key_hash)
    db.add(d)
    try:
        db.flush()
    except IntegrityError:
        _conflict(db, "device_code already exists")
    write_log(db, p.actor, "device_register", "Device", d.id, d.station_id, d.device_code)
    db.commit()
    return {"id": str(d.id), "device_code": d.device_code, "api_key": key, "note": "Store this key now; it is not shown again."}


@router.post("/devices/{device_id}/disable")
def disable_device(device_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_user("devices.manage"))):
    d = db.get(Device, device_id)
    if not d or not p.scope.allows_station(d.station_id):
        raise HTTPException(404, "Device not found")
    d.status = "disabled"
    write_log(db, p.actor, "device_disable", "Device", d.id, d.station_id, d.device_code)
    db.commit()
    return {"status": d.status}


# ---------------------------------------------------------------- users
class UserIn(BaseModel):
    email: str
    name: str
    password: str | None = Field(default=None, min_length=8)
    role: str
    scope_station_ids: list[uuid.UUID] = []
    scope_control_room_ids: list[uuid.UUID] = []
    scope_region_ids: list[uuid.UUID] = []
    vendor_id: uuid.UUID | None = None
    status: str = Field(default="active", pattern="^(active|disabled)$")


def _user(u: User) -> dict:
    return {"id": str(u.id), "email": u.email, "name": u.name, "role": u.role, "status": u.status, "vendor_id": str(u.vendor_id) if u.vendor_id else None,
            "scope_station_ids": u.scope_station_ids, "scope_control_room_ids": u.scope_control_room_ids,
            "scope_region_ids": u.scope_region_ids}


def _guard_protected(db: Session, p: Principal, *role_names: str):
    """Protected roles (admin, super_admin by default) can only be handed out / edited by `roles.protected` holders
    (Super Admin), i.e. an Admin cannot manage other admin accounts."""
    for n in role_names:
        r = db.get(Role, n)
        if not r:
            raise HTTPException(422, f"Unknown role {n}")
        if r.protected and not p.can("roles.protected"):
            raise HTTPException(403, "Only Super Admin can manage protected-role accounts")


@router.get("/users")
def list_users(db: Session = Depends(get_db), p: Principal = Depends(require_user("users.manage"))):
    return [_user(u) for u in db.query(User).order_by(User.name).all()]


@router.get("/users/amos")
def list_amos(db: Session = Depends(get_db), _: Principal = Depends(require_user("stations.manage"))):
    """Active users holding an AMO-scope role - candidates for the per-station AMO mapping."""
    rows = db.query(User).join(Role, Role.name == User.role).filter(Role.scope_level == "amo", User.status == "active").order_by(User.name).all()
    return [{"id": str(u.id), "name": u.name, "email": u.email} for u in rows]


def _require_control_room(db: Session, body: UserIn):
    role = db.get(Role, body.role)
    if role and role.scope_level == "control_room" and not body.scope_control_room_ids:
        raise HTTPException(422, "A control-room user must be assigned to at least one control room")
    for cid in body.scope_control_room_ids:
        if not db.get(ControlRoom, cid):
            raise HTTPException(404, "Invalid control_room id")


@router.post("/users", status_code=201)
def create_user(body: UserIn, db: Session = Depends(get_db), p: Principal = Depends(require_user("users.manage"))):
    _guard_protected(db, p, body.role)
    _require_control_room(db, body)
    if not body.password:
        raise HTTPException(422, "password is required")
    u = User(email=body.email.strip().lower(), name=body.name, password_hash=hash_password(body.password), role=body.role,
             scope_station_ids=[str(s) for s in body.scope_station_ids], scope_region_ids=[str(z) for z in body.scope_region_ids],
             scope_control_room_ids=[str(c) for c in body.scope_control_room_ids], vendor_id=body.vendor_id, status=body.status)
    db.add(u)
    try:
        db.flush()
    except IntegrityError:
        _conflict(db, "Email already exists")
    write_log(db, p.actor, "user_create", "User", u.id, reason=body.role)
    db.commit()
    return _user(u)


@router.put("/users/{user_id}")
def update_user(user_id: uuid.UUID, body: UserIn, db: Session = Depends(get_db), p: Principal = Depends(require_user("users.manage"))):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found")
    _guard_protected(db, p, u.role, body.role)
    _require_control_room(db, body)
    if u.id == p.user.id and (body.role != u.role or body.status != "active"):
        raise HTTPException(409, "You cannot change your own role or disable yourself")
    before = {"role": u.role, "status": u.status}
    u.name, u.role, u.status, u.vendor_id = body.name, body.role, body.status, body.vendor_id
    u.scope_station_ids = [str(s) for s in body.scope_station_ids]
    u.scope_region_ids = [str(z) for z in body.scope_region_ids]
    u.scope_control_room_ids = [str(c) for c in body.scope_control_room_ids]
    if body.password:
        u.password_hash = hash_password(body.password)
    write_log(db, p.actor, "role_change" if before["role"] != body.role else "user_update", "User", u.id,
              detail={"before": before, "after": {"role": u.role, "status": u.status}})
    db.commit()
    return _user(u)


# ---------------------------------------------------------------- settings
@router.get("/settings")
def get_settings(db: Session = Depends(get_db), _: Principal = Depends(require_user())):
    return settings_service.get_all(db)


@router.put("/settings")
def put_settings(values: dict[str, Any], db: Session = Depends(get_db), p: Principal = Depends(require_user("settings.manage"))):
    before = settings_service.get_all(db)
    for k, v in values.items():
        try:
            settings_service.set_value(db, k, v)
        except KeyError:
            raise HTTPException(422, f"Unknown setting {k}")
        except ValueError as e:
            db.rollback()
            raise HTTPException(422, str(e))
    write_log(db, p.actor, "settings_change", "System", "settings", detail={"before": {k: before[k] for k in values}, "after": values})
    db.commit()
    return settings_service.get_all(db)

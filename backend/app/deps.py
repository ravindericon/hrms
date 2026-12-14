"""Authentication + authorization dependencies. Every endpoint resolves a Principal (role/capabilities +
scope) - there is no implicit default role."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from uuid import UUID

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Device, Staff, User
from app.rbac import Scope, resolve_scope
from app.security import decode_token, hash_device_key

# What a registered kiosk/mobile device may do with its API key (scoped to its own station).
DEVICE_CAPABILITIES = {"attendance.ingest", "audit_attendance.respond", "face.match", "face.enroll", "staff.read",
                       "audit_attendance.read"}


@dataclass
class Principal:
    scope: Scope
    caps: set[str] = field(default_factory=set)
    user: User | None = None
    device: Device | None = None

    @property
    def actor(self) -> str:
        if self.user:
            return str(self.user.id)
        return f"device:{self.device.device_code}"

    def can(self, cap: str) -> bool:
        return cap in self.caps


def get_principal(authorization: str | None = Header(default=None), x_device_key: str | None = Header(default=None),
                  db: Session = Depends(get_db)) -> Principal:
    if x_device_key:
        device = db.query(Device).filter(Device.api_key_hash == hash_device_key(x_device_key)).first()
        if not device or device.status != "active":
            raise HTTPException(401, "Invalid device key")
        device.last_seen_at = datetime.now(timezone.utc)
        db.commit()
        return Principal(scope=Scope(station_ids={device.station_id}), caps=set(DEVICE_CAPABILITIES), device=device)
    if authorization and authorization.startswith("Bearer "):
        sub = decode_token(authorization[7:])
        user = db.get(User, UUID(sub)) if sub else None
        if not user or user.status != "active":
            raise HTTPException(401, "Invalid or expired token")
        return Principal(scope=resolve_scope(db, user), caps=set(user.role_obj.capabilities or []), user=user)
    raise HTTPException(401, "Authentication required")


def require(*caps: str):
    """Dependency factory: caller must hold ALL listed capabilities."""
    def dep(p: Principal = Depends(get_principal)) -> Principal:
        missing = [c for c in caps if c not in p.caps]
        if missing:
            raise HTTPException(403, f"Missing capability: {', '.join(missing)}")
        return p
    return dep


def require_user(*caps: str):
    """Like require() but device keys are not accepted (dashboard-only actions)."""
    def dep(p: Principal = Depends(require(*caps))) -> Principal:
        if p.user is None:
            raise HTTPException(403, "Dashboard login required")
        return p
    return dep


def scoped_staff(db: Session, p: Principal):
    """Staff query already restricted to the caller's station/region/vendor scope."""
    q = db.query(Staff)
    f = p.scope.station_filter(Staff.station_id)
    if f is not None:
        q = q.filter(f)
    if p.scope.vendor_id:
        q = q.filter(Staff.vendor_id == p.scope.vendor_id)
    elif p.user and p.user.role_obj.scope_level == "vendor":
        q = q.filter(Staff.id.is_(None))  # vendor user without a vendor_id sees nothing
    return q


def get_staff_in_scope(db: Session, p: Principal, staff_id: UUID) -> Staff:
    staff = scoped_staff(db, p).filter(Staff.id == staff_id).first()
    if not staff:
        # 404 for both missing and out-of-scope: do not leak existence across scopes
        raise HTTPException(404, "Invalid staff_id")
    return staff

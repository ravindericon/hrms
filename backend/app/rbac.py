"""Capability catalogue + default role seeds + scope resolution.

Capabilities are what code checks. Roles map to capability lists in the DB (editable by Super Admin);
a brand new role needs no code. `scope_level` on the role decides how the user's data scope resolves.
"""
from dataclasses import dataclass, field
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import Station, User

CAPABILITIES = {
    "dashboard.read": "View dashboards",
    "staff.read": "View staff", "staff.write": "Create/edit staff", "staff.blacklist": "Blacklist / whitelist staff",
    "staff.bulk_upload": "Bulk upload staff", "kyc.verify": "Verify KYC documents",
    "face.enroll": "Enroll face templates", "face.delete": "Delete face templates", "face.match": "Run face match",
    "attendance.read": "View attendance", "attendance.ingest": "Submit attendance events",
    "audit_attendance.read": "View audit-attendance requests", "audit_attendance.trigger": "Trigger audit attendance",
    "audit_attendance.respond": "Respond to audit attendance",
    "shifts.read": "View shifts/rosters", "shifts.write": "Manage shifts/rosters", "roster.generate": "Auto-generate rosters",
    "leave.read": "View leave", "leave.write": "Apply for leave", "leave.approve": "Approve/reject leave",
    "reports.read": "Run/export reports", "reports.muster_generate": "Generate muster roll",
    "auditlog.read": "View compliance audit log",
    "stations.manage": "Manage stations", "regions.manage": "Manage regions", "control_rooms.manage": "Manage control rooms & AMO mapping",
    "staff_fields.manage": "Configure staff fields", "geofence.manage": "Manage geo-fences",
    "vendors.manage": "Manage vendors", "devices.manage": "Manage devices",
    "users.manage": "Manage dashboard users", "roles.manage": "Create and edit roles & permissions",
    "roles.protected": "Manage the protected roles (Admin, Super Admin) and their accounts",
    "settings.manage": "Manage system settings",
    "payroll.manage": "Salaries, payroll runs and payslips of all employees",
    "feed.post": "Post announcements on the company feed and moderate it",
    "self.attendance": "Staff self-service: own face enrolment, punches and history (user app)",
}
ALL = list(CAPABILITIES)
_read = ["dashboard.read", "staff.read", "attendance.read", "audit_attendance.read", "shifts.read", "leave.read", "reports.read"]

_self = ["self.attendance"]  # can use the employee app (own punches, leave, regularization)

# General-purpose HRMS roles seeded on a fresh database. Admins can create more from Configuration -> Roles.
# scope_level: global (all branches) | region | station (= branch; listed branches only)
DEFAULT_ROLES = [
    dict(name="super_admin", label="Super Admin", scope_level="global", protected=True, capabilities=ALL),
    dict(name="admin", label="Admin", scope_level="global", protected=True,
         capabilities=[c for c in ALL if c != "roles.protected"]),
    dict(name="hr_manager", label="HR Manager", scope_level="global", protected=False,
         capabilities=_read + _self + ["staff.write", "staff.blacklist", "staff.bulk_upload", "kyc.verify", "face.enroll",
                                       "face.delete", "audit_attendance.trigger", "shifts.write", "roster.generate",
                                       "leave.write", "leave.approve", "reports.muster_generate", "auditlog.read",
                                       "settings.manage", "staff_fields.manage", "payroll.manage", "feed.post"]),
    dict(name="manager", label="Manager", scope_level="station", protected=False,
         capabilities=_read + _self + ["audit_attendance.trigger"]),
    dict(name="staff", label="Employee", scope_level="station", protected=False, capabilities=_self),
]

# Roles of the original fuel-station deployment. Not seeded any more; kept so the scope levels they use
# (amo, control_room, vendor) stay covered by the test-suite.
LEGACY_FUEL_STATION_ROLES = [
    dict(name="station_operator", label="Station Operator", scope_level="station", protected=False,
         capabilities=_read + ["staff.write", "kyc.verify", "face.enroll", "attendance.ingest", "audit_attendance.trigger",
                               "shifts.write", "leave.write", "leave.approve", "staff.bulk_upload", "face.match"]),
    dict(name="control_room", label="Control Room", scope_level="control_room", protected=False,
         capabilities=_read + ["staff.write", "kyc.verify", "face.enroll", "audit_attendance.trigger", "shifts.write", "leave.approve",
                               "leave.write", "staff.bulk_upload", "reports.muster_generate"]),
    dict(name="amo", label="Area Marketing Officer", scope_level="amo", protected=False,
         capabilities=_read + ["staff.blacklist", "audit_attendance.trigger", "leave.approve", "kyc.verify", "reports.muster_generate"]),
    dict(name="central_admin", label="Central Administration", scope_level="global", protected=False,
         capabilities=_read + ["staff.write", "staff.blacklist", "staff.bulk_upload", "kyc.verify", "audit_attendance.trigger",
                               "shifts.write", "roster.generate", "leave.approve", "reports.muster_generate", "auditlog.read",
                               "stations.manage", "regions.manage", "control_rooms.manage", "geofence.manage", "vendors.manage",
                               "devices.manage", "settings.manage", "staff_fields.manage", "face.enroll", "face.delete"]),
    dict(name="vendor", label="Vendor", scope_level="vendor", protected=False,
         capabilities=["dashboard.read", "staff.read", "attendance.read", "reports.read", "leave.read"]),
]


@dataclass
class Scope:
    is_global: bool = False
    station_ids: set[UUID] = field(default_factory=set)
    vendor_id: UUID | None = None   # additionally restricts staff to this vendor

    def allows_station(self, station_id: UUID) -> bool:
        return self.is_global or station_id in self.station_ids

    def require_station(self, station_id: UUID) -> None:
        if not self.allows_station(station_id):
            raise HTTPException(403, "Station outside your scope")

    def station_filter(self, column):
        """Criterion limiting a station_id column to this scope; None when unrestricted."""
        return None if self.is_global else column.in_(self.station_ids or [UUID(int=0)])


def resolve_scope(db: Session, user: User) -> Scope:
    level = user.role_obj.scope_level
    if level == "global":
        return Scope(is_global=True)
    if level == "vendor":
        # a vendor with no vendor_id sees nothing
        return Scope(is_global=True, vendor_id=user.vendor_id) if user.vendor_id else Scope(station_ids=set())
    direct = {UUID(s) for s in (user.scope_station_ids or [])}
    if level == "region":
        ids = [UUID(z) for z in (user.scope_region_ids or [])]
        found = {s for (s,) in db.query(Station.id).filter(Station.region_id.in_(ids)).all()} if ids else set()
        return Scope(station_ids=found | direct)
    if level == "control_room":
        ids = [UUID(c) for c in (user.scope_control_room_ids or [])]
        found = {s for (s,) in db.query(Station.id).filter(Station.control_room_id.in_(ids)).all()} if ids else set()
        return Scope(station_ids=found | direct)
    if level == "amo":  # stations the AMO is mapped to (Station.amo_user_id)
        found = {s for (s,) in db.query(Station.id).filter(Station.amo_user_id == user.id).all()}
        return Scope(station_ids=found | direct)
    return Scope(station_ids={UUID(s) for s in (user.scope_station_ids or [])} | _team_stations(db, user))


def _team_stations(db: Session, user: User) -> set[UUID]:
    """A reporting manager also sees the branches where the people they manage work."""
    from app.models import Staff
    return {s for (s,) in db.query(Staff.station_id).filter(Staff.manager_user_id == user.id).distinct().all()}


def has_capability(user: User, cap: str) -> bool:
    return cap in (user.role_obj.capabilities or [])

"""Relational model. Face templates live in the separate `biometric` schema."""
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text,
                        UniqueConstraint, Uuid)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def pk() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, primary_key=True, default=uuid.uuid4)


class Role(Base):
    """Role -> capability list. Fully configuration data (Core Rule #10)."""
    __tablename__ = "roles"
    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    label: Mapped[str] = mapped_column(String(128))
    # station | control_room | amo | region | vendor | global  -> how a user's data scope is resolved
    scope_level: Mapped[str] = mapped_column(String(16), default="station")
    capabilities: Mapped[list] = mapped_column(JSONB, default=list)
    # protected roles can only be assigned/modified by holders of `roles.manage`
    protected: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Region(Base):
    __tablename__ = "regions"
    id: Mapped[uuid.UUID] = pk()
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(128))
    support_contact: Mapped[str | None] = mapped_column(String(256), nullable=True)  # on-site rollout contact
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ControlRoom(Base):
    """A control room supervises a group of stations inside one region (same hierarchy as the DPR system:
    Region -> Control Room -> Station, with an AMO mapped per station)."""
    __tablename__ = "control_rooms"
    id: Mapped[uuid.UUID] = pk()
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(128))
    region_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("regions.id"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Vendor(Base):
    __tablename__ = "vendors"
    id: Mapped[uuid.UUID] = pk()
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(16), default="active")


class Station(Base):
    __tablename__ = "stations"
    id: Mapped[uuid.UUID] = pk()
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(128))
    region_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("regions.id"), index=True)
    control_room_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("control_rooms.id"), nullable=True, index=True)
    # the AMO responsible for this station (one AMO per station; an AMO can hold many stations)
    amo_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", use_alter=True), nullable=True, index=True)
    # {"type":"circle","center":[lat,lon],"radius_m":150} | {"type":"polygon","coordinates":[[lat,lon],...]}
    geo_fence: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    address: Mapped[str] = mapped_column(String(256), default="")
    timezone: Mapped[str] = mapped_column(String(48), default="Asia/Kolkata")
    status: Mapped[str] = mapped_column(String(16), default="active")
    settings: Mapped[dict] = mapped_column(JSONB, default=dict)  # per-station overrides of system settings
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    region: Mapped[Region] = relationship(foreign_keys=[region_id])


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = pk()
    email: Mapped[str] = mapped_column(String(256), unique=True)
    name: Mapped[str] = mapped_column(String(128))
    password_hash: Mapped[str] = mapped_column(String(128))
    role: Mapped[str] = mapped_column(ForeignKey("roles.name"))
    scope_station_ids: Mapped[list] = mapped_column(JSONB, default=list)
    scope_control_room_ids: Mapped[list] = mapped_column(JSONB, default=list)
    scope_region_ids: Mapped[list] = mapped_column(JSONB, default=list)
    vendor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("vendors.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    role_obj: Mapped[Role] = relationship(lazy="joined")


class Device(Base):
    """Kiosk / mobile device registered to a station. Authenticates with an API key (hash stored)."""
    __tablename__ = "devices"
    id: Mapped[uuid.UUID] = pk()
    device_code: Mapped[str] = mapped_column(String(64), unique=True)
    station_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stations.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16), default="kiosk")  # kiosk | mobile
    api_key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[str] = mapped_column(String(16), default="active")
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    push_token: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Staff(Base):
    __tablename__ = "staff"
    id: Mapped[uuid.UUID] = pk()
    employee_code: Mapped[str] = mapped_column(String(32), unique=True)
    station_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stations.id"), index=True)
    vendor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("vendors.id"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(128))
    contact_number: Mapped[str] = mapped_column(String(20))
    # active | blacklisted | inactive | pending_kyc
    status: Mapped[str] = mapped_column(String(16), default="pending_kyc", index=True)
    enrolled_via: Mapped[str] = mapped_column(String(24), default="web")  # kiosk | mobile_self_onboard | bulk_upload | web
    custom_fields: Mapped[dict] = mapped_column(JSONB, default=dict)  # values for admin-defined StaffFieldDef keys
    has_face_template: Mapped[bool] = mapped_column(Boolean, default=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)  # self-service login
    # reporting manager (any active login): approves this staff member's leave, in the dashboard or the app
    manager_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    # default shift (date-specific overrides: ShiftAssignment)
    shift_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("shifts.id", use_alter=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    station: Mapped[Station] = relationship()
    manager: Mapped["User | None"] = relationship(foreign_keys=[manager_user_id])
    user: Mapped["User | None"] = relationship(foreign_keys=[user_id])
    documents: Mapped[list["StaffDocument"]] = relationship(back_populates="staff", cascade="all, delete-orphan")


class StaffFieldDef(Base):
    """Admin-configurable extra staff fields (core fields - code, name, contact, station, vendor - stay fixed)."""
    __tablename__ = "staff_field_defs"
    key: Mapped[str] = mapped_column(String(48), primary_key=True)
    label: Mapped[str] = mapped_column(String(96))
    field_type: Mapped[str] = mapped_column(String(12), default="text")  # text | number | date | select | boolean
    required: Mapped[bool] = mapped_column(Boolean, default=False)
    options: Mapped[list] = mapped_column(JSONB, default=list)  # choices for select
    show_in_list: Mapped[bool] = mapped_column(Boolean, default=False)   # list + station-wise report column
    sort_order: Mapped[int] = mapped_column(Integer, default=100)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class StaffDocument(Base):
    __tablename__ = "staff_documents"
    id: Mapped[uuid.UUID] = pk()
    staff_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff.id"), index=True)
    doc_type: Mapped[str] = mapped_column(String(48))  # aadhaar | pan | police_verification | medical | ...
    file_ref: Mapped[str | None] = mapped_column(String(512), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending | verified | rejected
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    verified_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # employee documents: number (PAN / Aadhaar / UAN ...), extra details (degree, board, year, score) and the file
    doc_number: Mapped[str | None] = mapped_column(String(64), nullable=True)
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    file_path: Mapped[str | None] = mapped_column(String(512), nullable=True)   # relative to UPLOAD_DIR
    file_name: Mapped[str | None] = mapped_column(String(256), nullable=True)
    content_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    file_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    uploaded_by: Mapped[str | None] = mapped_column(String(64), nullable=True)  # user id
    uploaded_via: Mapped[str] = mapped_column(String(12), default="dashboard")   # app | dashboard
    reject_reason: Mapped[str | None] = mapped_column(String(256), nullable=True)
    staff: Mapped[Staff] = relationship(back_populates="documents")


class FaceTemplate(Base):
    """Stored in a separate schema so DB grants can restrict it independently of staff PII."""
    __tablename__ = "face_templates"
    __table_args__ = {"schema": "biometric"}
    staff_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)  # no FK: separate store
    station_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)  # denormalised for roster-wide matching
    template_encrypted: Mapped[bytes] = mapped_column()
    dimensions: Mapped[int] = mapped_column(Integer)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Shift(Base):
    """Work shift + attendance rules. station_id NULL = company-wide shift (any branch)."""
    __tablename__ = "shifts"
    id: Mapped[uuid.UUID] = pk()
    station_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("stations.id"), index=True, nullable=True)
    name: Mapped[str] = mapped_column(String(64))
    start_time: Mapped[str] = mapped_column(String(5))  # HH:MM local
    end_time: Mapped[str] = mapped_column(String(5))
    policy_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="active")
    grace_minutes: Mapped[int] = mapped_column(Integer, default=15)          # late after start + grace
    full_day_minutes: Mapped[int] = mapped_column(Integer, default=540)      # worked >= this -> present (even if late)
    half_day_minutes: Mapped[int] = mapped_column(Integer, default=270)      # worked >= this -> half day, below -> absent
    weekly_offs: Mapped[list] = mapped_column(JSONB, default=lambda: [6])    # 0=Mon .. 6=Sun


class RosterPolicy(Base):
    __tablename__ = "roster_policies"
    id: Mapped[uuid.UUID] = pk()
    station_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stations.id"), index=True)
    name: Mapped[str] = mapped_column(String(64))
    rotation_days: Mapped[int] = mapped_column(Integer, default=7)   # rotate shift every N days
    max_consecutive_same_shift: Mapped[int] = mapped_column(Integer, default=7)
    max_consecutive_same_nozzle: Mapped[int] = mapped_column(Integer, default=3)
    weekly_off_weekday: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 0=Mon .. 6=Sun
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # nozzles / work points at the branch (0 = no nozzle rotation); numbered 1..nozzle_count
    nozzle_count: Mapped[int] = mapped_column(Integer, default=0)
    # nightly automation keeps the roster (and nozzles) generated `horizon_days` ahead
    auto_generate: Mapped[bool] = mapped_column(Boolean, default=False)
    horizon_days: Mapped[int] = mapped_column(Integer, default=14)


class ShiftAssignment(Base):
    __tablename__ = "shift_assignments"
    __table_args__ = (UniqueConstraint("staff_id", "shift_id", "date"), Index("ix_assign_station_date", "station_id", "date"))
    id: Mapped[uuid.UUID] = pk()
    staff_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff.id"), index=True)
    shift_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("shifts.id"))
    station_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stations.id"))
    date: Mapped[date] = mapped_column(Date)
    generated_by: Mapped[str] = mapped_column(String(8), default="manual")  # auto | manual


class NozzleAllotment(Base):
    __tablename__ = "nozzle_allotments"
    __table_args__ = (Index("ix_nozzle_station_date", "station_id", "date"),)
    id: Mapped[uuid.UUID] = pk()
    station_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stations.id"))
    staff_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff.id"), index=True)
    nozzle_number: Mapped[str] = mapped_column(String(16))
    shift_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("shifts.id"))
    date: Mapped[date] = mapped_column(Date)
    generated_by: Mapped[str] = mapped_column(String(8), default="manual")  # auto | manual


class ComplianceAlert(Base):
    """Raised by the nightly compliance checks; one row per condition (`key`), cleared automatically when it goes away."""
    __tablename__ = "compliance_alerts"
    id: Mapped[uuid.UUID] = pk()
    key: Mapped[str] = mapped_column(String(200), unique=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)
    severity: Mapped[str] = mapped_column(String(8), default="medium")  # high | medium | low
    station_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("stations.id"), nullable=True, index=True)
    staff_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("staff.id", ondelete="CASCADE"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(240))
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(12), default="open", index=True)  # open | resolved | cleared
    first_seen: Mapped[date] = mapped_column(Date)
    last_seen: Mapped[date] = mapped_column(Date)
    resolved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)


class JobRun(Base):
    """Last run of each nightly automation job (so a job runs once a day even with frequent scheduler ticks)."""
    __tablename__ = "job_runs"
    name: Mapped[str] = mapped_column(String(48), primary_key=True)
    last_run_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)


class AttendanceEvent(Base):
    __tablename__ = "attendance_events"
    __table_args__ = (Index("ix_att_station_time", "station_id", "captured_at_utc"),
                      Index("ix_att_staff_time", "staff_id", "captured_at_utc"))
    id: Mapped[uuid.UUID] = pk()
    client_uuid: Mapped[uuid.UUID] = mapped_column(Uuid, unique=True)
    staff_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff.id"))
    station_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stations.id"))
    device_id: Mapped[str] = mapped_column(String(64))
    punch_type: Mapped[str] = mapped_column(String(3))
    capture_method: Mapped[str] = mapped_column(String(8))
    captured_at_local: Mapped[datetime] = mapped_column(DateTime(timezone=False))
    captured_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    gps_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    gps_lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    gps_accuracy_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    geo_fence_result: Mapped[bool | None] = mapped_column(Boolean, nullable=True)  # server-validated
    geo_distance_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    face_match_score: Mapped[float] = mapped_column(Float)            # SERVER-computed
    client_face_match_score: Mapped[float | None] = mapped_column(Float, nullable=True)  # as claimed by device
    face_match_passed: Mapped[bool] = mapped_column(Boolean)
    is_offline_captured: Mapped[bool] = mapped_column(Boolean, default=False)
    shift_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("shifts.id"), nullable=True)
    # accepted | rejected  (rejected events are kept: nothing is silently lost)
    status: Mapped[str] = mapped_column(String(10), default="accepted", index=True)
    reject_reason: Mapped[str | None] = mapped_column(String(128), nullable=True)


class AuditAttendanceRequest(Base):
    __tablename__ = "audit_attendance_requests"
    __table_args__ = (Index("ix_aar_station_status", "station_id", "response_status"),)
    id: Mapped[uuid.UUID] = pk()
    staff_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff.id"), index=True)
    station_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stations.id"))
    triggered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    respond_by: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)   # device capture time
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)     # server receipt
    response_status: Mapped[str] = mapped_column(String(16), default="pending")
    response_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    responded_offline: Mapped[bool] = mapped_column(Boolean, default=False)
    face_match_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    response_client_uuid: Mapped[uuid.UUID | None] = mapped_column(Uuid, unique=True, nullable=True)
    alert_channel: Mapped[str] = mapped_column(String(16), default="both")
    trigger_source: Mapped[str] = mapped_column(String(16), default="scheduler")  # scheduler | manual
    triggered_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    note: Mapped[str | None] = mapped_column(String(256), nullable=True)


class Notification(Base):
    """Outbox consumed by Phase 2 push/kiosk-buzzer clients (poll or push worker)."""
    __tablename__ = "notifications"
    id: Mapped[uuid.UUID] = pk()
    station_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stations.id"), index=True)
    staff_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True, index=True)
    channel: Mapped[str] = mapped_column(String(16))  # push | kiosk_buzzer
    kind: Mapped[str] = mapped_column(String(32))
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(12), default="queued")  # queued | delivered | failed
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Holiday(Base):
    """Holiday calendar. region_id NULL = applies to every station; otherwise only that region's stations.
    Holidays are non-working days: they are not counted in leave days."""
    __tablename__ = "holidays"
    __table_args__ = (UniqueConstraint("date", "region_id", name="uq_holiday_date_region"),)
    id: Mapped[uuid.UUID] = pk()
    date: Mapped[date] = mapped_column(Date, index=True)
    name: Mapped[str] = mapped_column(String(96))
    kind: Mapped[str] = mapped_column(String(16), default="national")  # national | festival | regional | company
    region_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("regions.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RegularizationRequest(Base):
    """Staff asks to correct a day's attendance (forgot to punch IN / OUT / both). On approval the server adds the
    missing punch(es) as accepted events marked `device_id = regularized:<request id>`."""
    __tablename__ = "regularization_requests"
    id: Mapped[uuid.UUID] = pk()
    staff_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff.id"), index=True)
    station_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stations.id"))
    date: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(16))  # missed_in | missed_out | full_day
    in_time: Mapped[str | None] = mapped_column(String(5), nullable=True)   # HH:MM station-local
    out_time: Mapped[str | None] = mapped_column(String(5), nullable=True)
    reason: Mapped[str] = mapped_column(String(256))
    status: Mapped[str] = mapped_column(String(12), default="pending", index=True)  # pending|approved|rejected|cancelled
    approver_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True, index=True)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(String(256), nullable=True)
    applied_via: Mapped[str] = mapped_column(String(12), default="app")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LeaveType(Base):
    """Configurable leave catalogue (Configuration -> Leave types)."""
    __tablename__ = "leave_types"
    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    annual_quota: Mapped[float | None] = mapped_column(Float, nullable=True)  # days per calendar year; None = no limit
    requires_reason: Mapped[bool] = mapped_column(Boolean, default=False)
    description: Mapped[str] = mapped_column(String(256), default="")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class LeaveRequest(Base):
    __tablename__ = "leave_requests"
    id: Mapped[uuid.UUID] = pk()
    staff_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff.id"), index=True)
    station_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stations.id"))
    leave_type: Mapped[str] = mapped_column(String(32))  # casual | sick | outdoor_duty | ...
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    reason: Mapped[str | None] = mapped_column(String(256), nullable=True)
    status: Mapped[str] = mapped_column(String(12), default="pending")
    decided_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    reconciled: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    days: Mapped[float | None] = mapped_column(Float, nullable=True)  # calendar days, inclusive
    approver_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True, index=True)  # manager at apply time
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(String(256), nullable=True)
    applied_via: Mapped[str] = mapped_column(String(12), default="dashboard")  # dashboard | app


class MusterRollEntry(Base):
    __tablename__ = "muster_roll_entries"
    __table_args__ = (UniqueConstraint("station_id", "period", "staff_id"),)
    id: Mapped[uuid.UUID] = pk()
    station_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stations.id"))
    period: Mapped[str] = mapped_column(String(7))
    staff_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff.id"))
    days_present: Mapped[int] = mapped_column(Integer)
    days_absent: Mapped[int] = mapped_column(Integer)
    days_leave: Mapped[int] = mapped_column(Integer, default=0)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_auditlog_station_time", "station_id", "timestamp"),)
    id: Mapped[uuid.UUID] = pk()
    actor_user_id: Mapped[str] = mapped_column(String(64))  # user uuid, device:<code> or system
    action: Mapped[str] = mapped_column(String(64), index=True)
    target_type: Mapped[str] = mapped_column(String(48))
    target_id: Mapped[str] = mapped_column(String(64))
    station_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    detail: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class BulkUploadBatch(Base):
    __tablename__ = "bulk_upload_batches"
    id: Mapped[uuid.UUID] = pk()
    uploaded_by: Mapped[uuid.UUID] = mapped_column(Uuid)
    filename: Mapped[str] = mapped_column(String(256))
    total_rows: Mapped[int] = mapped_column(Integer, default=0)
    imported: Mapped[int] = mapped_column(Integer, default=0)
    failed: Mapped[int] = mapped_column(Integer, default=0)
    failures: Mapped[list] = mapped_column(JSONB, default=list)  # [{row, error, data}]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SystemSetting(Base):
    __tablename__ = "system_settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONB)  # {"v": <value>}
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class SalaryStructure(Base):
    """Monthly salary set-up for one employee (+ bank account for the credit)."""
    __tablename__ = "salary_structures"
    staff_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff.id"), primary_key=True)
    monthly_gross: Mapped[float] = mapped_column(Float)
    basic_pct: Mapped[float] = mapped_column(Float, default=50.0)          # % of gross
    hra_pct_of_basic: Mapped[float] = mapped_column(Float, default=50.0)   # % of basic
    pf_enabled: Mapped[bool] = mapped_column(Boolean, default=True)        # employee PF 12% of basic (basic capped 15,000)
    professional_tax: Mapped[float] = mapped_column(Float, default=200.0)
    bank_name: Mapped[str | None] = mapped_column(String(96), nullable=True)
    account_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ifsc: Mapped[str | None] = mapped_column(String(16), nullable=True)
    account_holder: Mapped[str | None] = mapped_column(String(128), nullable=True)
    effective_from: Mapped[date] = mapped_column(Date, default=date.today)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class PayrollRun(Base):
    __tablename__ = "payroll_runs"
    id: Mapped[uuid.UUID] = pk()
    period: Mapped[str] = mapped_column(String(7), unique=True)  # YYYY-MM
    status: Mapped[str] = mapped_column(String(12), default="generated")  # generated | paid
    credit_date: Mapped[date] = mapped_column(Date)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    generated_by: Mapped[str] = mapped_column(String(64), default="system")
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    totals: Mapped[dict] = mapped_column(JSONB, default=dict)


class Payslip(Base):
    __tablename__ = "payslips"
    __table_args__ = (UniqueConstraint("staff_id", "period", name="uq_payslip_staff_period"),)
    id: Mapped[uuid.UUID] = pk()
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payroll_runs.id"), index=True)
    staff_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff.id"), index=True)
    period: Mapped[str] = mapped_column(String(7))
    days_in_month: Mapped[int] = mapped_column(Integer)
    paid_days: Mapped[float] = mapped_column(Float)
    lop_days: Mapped[float] = mapped_column(Float)
    attendance: Mapped[dict] = mapped_column(JSONB, default=dict)   # counts per day status
    earnings: Mapped[list] = mapped_column(JSONB, default=list)     # [{name, full, amount}]
    deductions: Mapped[list] = mapped_column(JSONB, default=list)   # [{name, amount}]
    gross_earnings: Mapped[float] = mapped_column(Float)
    total_deductions: Mapped[float] = mapped_column(Float)
    net_pay: Mapped[float] = mapped_column(Float)
    bank: Mapped[dict] = mapped_column(JSONB, default=dict)         # snapshot (masked account)
    status: Mapped[str] = mapped_column(String(12), default="generated")  # generated | verified | query | paid
    employee_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    query_text: Mapped[str | None] = mapped_column(String(512), nullable=True)
    query_reply: Mapped[str | None] = mapped_column(String(512), nullable=True)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class FeedPost(Base):
    """Company feed. Event posts (birthday, anniversary, new joiner, holiday) are created by the daily job and are
    unique per (kind, staff, date); announcements are written by HR."""
    __tablename__ = "feed_posts"
    __table_args__ = (UniqueConstraint("kind", "staff_id", "event_date", name="uq_feed_event"),)
    id: Mapped[uuid.UUID] = pk()
    kind: Mapped[str] = mapped_column(String(16), index=True)  # birthday | anniversary | new_joiner | holiday | announcement
    staff_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("staff.id"), nullable=True)
    event_date: Mapped[date] = mapped_column(Date, index=True)
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text, default="")
    meta: Mapped[dict] = mapped_column(JSONB, default=dict)       # e.g. {"years": 3}
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[str] = mapped_column(String(64), default="system")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class FeedReaction(Base):
    __tablename__ = "feed_reactions"
    __table_args__ = (UniqueConstraint("post_id", "user_id", name="uq_feed_reaction"),)
    id: Mapped[uuid.UUID] = pk()
    post_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("feed_posts.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    reaction: Mapped[str] = mapped_column(String(12))  # like | celebrate | love
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class FeedComment(Base):
    __tablename__ = "feed_comments"
    id: Mapped[uuid.UUID] = pk()
    post_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("feed_posts.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    text: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

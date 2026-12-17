"""Configurable thresholds. System default < DB system_settings < per-station override."""
from sqlalchemy.orm import Session

from app.models import Station, SystemSetting

DEFAULTS: dict = {
    "face_match_threshold": 0.80,            # cosine similarity required to pass
    "audit_response_window_minutes": 10,
    "audit_offline_grace_minutes": 120,      # how long after the deadline an offline response may still sync in
    "audit_enabled": True,
    "audit_probability_per_tick": 0.05,      # per on-duty staff per scheduler tick
    "audit_tick_minutes": 15,
    "audit_min_gap_minutes": 120,            # don't re-audit the same staff sooner than this
    "audit_alert_channel": "both",           # push | kiosk_buzzer | both
    "max_clock_skew_minutes": 5,             # reject device timestamps further in the future than this
    "geo_max_accuracy_m": 100,               # reject mobile punches with worse GPS accuracy
    "long_leave_days": 7,
    "repetitive_shift_threshold": 7,         # same shift on >= N consecutive days
    "repetitive_nozzle_threshold": 3,
    "doc_expiry_warn_days": 30,
    "biometric_retention_days_after_inactive": 90,
    "face_embedding_dims": 128,
    # user-app punches are matched by the server face engine (InsightFace ArcFace, 512-d); its own cosine threshold
    "face_engine_match_threshold": 0.45,
    # payroll: previous month's payslips are generated on this day/hour (IST); salary is credited on salary_credit_day
    "payroll_generate_day": 1,
    "payroll_generate_hour": 9,
    "salary_credit_day": 7,
    "payroll_auto_mark_paid": True,
    # new employees can register themselves from the mobile app (they start as pending KYC until HR activates them)
    "self_onboarding_enabled": True,
    # nightly automation (roster/nozzles ahead, month-end muster roll, compliance checks) runs once a day after this IST hour
    "automation_enabled": True,
    "automation_hour": 1,
    "absence_alert_days": 3,                 # compliance alert: absent this many working days in a row
    "kyc_pending_alert_days": 7,             # compliance alert: joiner still pending KYC after this many days
}


def _stored(db: Session) -> dict:
    return {s.key: s.value.get("v") for s in db.query(SystemSetting).all()}


def get_all(db: Session) -> dict:
    return {**DEFAULTS, **_stored(db)}


def get(db: Session, key: str, station: Station | None = None):
    if station is not None and key in (station.settings or {}):
        return station.settings[key]
    row = db.get(SystemSetting, key)
    if row is not None:
        return row.value.get("v")
    return DEFAULTS[key]


def set_value(db: Session, key: str, value) -> None:
    if key not in DEFAULTS:
        raise KeyError(key)
    default = DEFAULTS[key]
    ok = (isinstance(value, bool) if isinstance(default, bool)
          else isinstance(value, str) if isinstance(default, str)
          else isinstance(value, (int, float)) and not isinstance(value, bool))
    if not ok:
        raise ValueError(f"{key}: expected {type(default).__name__}")
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value < 0:
        raise ValueError(f"{key}: must be >= 0")
    row = db.get(SystemSetting, key)
    if row:
        row.value = {"v": value}
    else:
        db.add(SystemSetting(key=key, value={"v": value}))

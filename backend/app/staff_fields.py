"""Admin-configurable staff fields: definitions live in `staff_field_defs`, values in `staff.custom_fields`."""
from datetime import date

from sqlalchemy.orm import Session

from app.models import StaffFieldDef

TYPES = ("text", "number", "date", "select", "boolean")


class FieldError(ValueError):
    pass


def active_defs(db: Session) -> list[StaffFieldDef]:
    return db.query(StaffFieldDef).filter(StaffFieldDef.active.is_(True)).order_by(StaffFieldDef.sort_order, StaffFieldDef.key).all()


def _coerce(d: StaffFieldDef, raw):
    if raw is None or (isinstance(raw, str) and raw.strip() == ""):
        return None
    if d.field_type == "text":
        return str(raw).strip()[:500]
    if d.field_type == "number":
        try:
            n = float(raw)
        except (TypeError, ValueError):
            raise FieldError(f"{d.label}: must be a number")
        return int(n) if n.is_integer() else n
    if d.field_type == "date":
        try:
            return date.fromisoformat(str(raw)[:10]).isoformat()
        except ValueError:
            raise FieldError(f"{d.label}: must be a date (YYYY-MM-DD)")
    if d.field_type == "boolean":
        if isinstance(raw, bool):
            return raw
        if str(raw).strip().lower() in ("true", "yes", "1", "y"):
            return True
        if str(raw).strip().lower() in ("false", "no", "0", "n"):
            return False
        raise FieldError(f"{d.label}: must be yes/no")
    if d.field_type == "select":
        v = str(raw).strip()
        if v not in (d.options or []):
            raise FieldError(f"{d.label}: must be one of {', '.join(d.options or [])}")
        return v
    raise FieldError(f"{d.label}: unsupported type")


def clean(db: Session, values: dict | None, existing: dict | None = None, require_all: bool = True) -> dict:
    """Validate submitted values against the ACTIVE definitions. Returns the merged dict to store.
    Unknown/inactive keys are rejected; required fields are enforced when `require_all` (create)."""
    values = values or {}
    defs = {d.key: d for d in active_defs(db)}
    unknown = [k for k in values if k not in defs]
    if unknown:
        raise FieldError(f"Unknown or disabled staff field(s): {', '.join(unknown)}")
    out = dict(existing or {})
    for k, d in defs.items():
        if k in values:
            v = _coerce(d, values[k])
            if v is None:
                out.pop(k, None)
            else:
                out[k] = v
        if d.required and require_all and out.get(k) in (None, ""):
            raise FieldError(f"{d.label} is required")
    return out

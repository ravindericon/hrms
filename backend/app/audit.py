import logging
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import AuditLog

logger = logging.getLogger("hrms.audit")


def write_log(db: Session, actor: str | UUID, action: str, target_type: str, target_id,
              station_id: UUID | None = None, reason: str | None = None, detail: dict | None = None) -> AuditLog:
    """Adds to the caller's transaction (commit together with the change it records)."""
    rec = AuditLog(actor_user_id=str(actor), action=action, target_type=target_type, target_id=str(target_id),
                   station_id=station_id, reason=reason, detail=detail)
    db.add(rec)
    logger.info("[Station: %s] %s by %s on %s %s", station_id, action, actor, target_type, target_id)
    return rec

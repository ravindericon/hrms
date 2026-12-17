"""In-process scheduler: audit sampling/time-outs and biometric retention. For multi-instance deployments run
exactly one scheduler (RUN_SCHEDULER=true on a single worker) - the audit tick honours min-gap/pending checks."""
import asyncio
import logging
from datetime import datetime, timedelta, timezone

from app import audit_service, settings_service
from app.audit import write_log
from app.db import SessionLocal
from app.models import FaceTemplate, Staff

logger = logging.getLogger("hrms.scheduler")


def purge_inactive_biometrics(db) -> int:
    """Retention: delete face templates of staff inactive longer than the configured period."""
    days = int(settings_service.get(db, "biometric_retention_days_after_inactive"))
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    rows = db.query(Staff).filter(Staff.status == "inactive", Staff.has_face_template.is_(True), Staff.updated_at < cutoff).all()
    for s in rows:
        t = db.get(FaceTemplate, s.id)
        if t:
            db.delete(t)
        s.has_face_template = False
        write_log(db, "system", "face_template_delete", "FaceTemplate", s.id, s.station_id,
                  f"retention policy ({days}d after inactive)")
    db.commit()
    return len(rows)


def tick_once() -> dict:
    from app import payroll_service
    with SessionLocal() as db:
        res = audit_service.run_scheduler_tick(db)
        res["biometrics_purged"] = purge_inactive_biometrics(db)
        try:
            from app import feed_service
            res["feed_posts"] = feed_service.tick(db)
        except Exception:  # noqa: BLE001
            db.rollback()
            logger.exception("feed tick failed")
        try:
            res.update(payroll_service.scheduled_tick(db))
        except Exception:  # noqa: BLE001 - payroll must never stop the other jobs
            db.rollback()
            logger.exception("payroll tick failed")
        try:
            from app import automation_service
            res["automation"] = automation_service.tick(db)
        except Exception:  # noqa: BLE001
            db.rollback()
            logger.exception("automation tick failed")
        return res


async def run_forever():
    minutes = 1
    while True:
        try:
            with SessionLocal() as db:
                minutes = int(settings_service.get(db, "audit_tick_minutes"))
            res = await asyncio.to_thread(tick_once)
            if any(res.values()):
                logger.info("scheduler tick: %s", res)
        except Exception:  # noqa: BLE001
            logger.exception("scheduler tick failed")
            minutes = 1
        await asyncio.sleep(max(1, minutes) * 60)

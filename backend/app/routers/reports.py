import re
import uuid
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.audit import write_log
from app.db import get_db
from app.deps import Principal, require
from app.reports import REGISTRY, to_json, to_pdf, to_xlsx
from app.reports.definitions import Ctx, persist_muster

router = APIRouter(prefix="/api/reports", tags=["reports"])
PERIOD = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _ctx(db: Session, p: Principal, station_id, date_from, date_to, period) -> Ctx:
    if station_id:
        p.scope.require_station(station_id)
    today = date.today()
    end = date_to or today
    start = date_from or end - timedelta(days=29)
    if end < start or (end - start).days > 366:
        raise HTTPException(422, "Invalid date range (max 366 days)")
    period = period or today.strftime("%Y-%m")
    if not PERIOD.match(period):
        raise HTTPException(422, "period must be YYYY-MM")
    return Ctx(db, p, station_id, start, end, period)


@router.get("")
def catalogue(_: Principal = Depends(require("reports.read"))):
    return [{"key": d.key, "title": d.title, "description": d.description, "params": d.params} for d in REGISTRY.values()]


@router.get("/{key}")
def run(key: str, format: str = "json", station_id: uuid.UUID | None = None, date_from: date | None = None, date_to: date | None = None,
        period: str | None = None, db: Session = Depends(get_db), p: Principal = Depends(require("reports.read"))):
    defn = REGISTRY.get(key)
    if not defn:
        raise HTTPException(404, "Unknown report")
    if format not in ("json", "xlsx", "pdf"):
        raise HTTPException(422, "format must be json, xlsx or pdf")
    res = defn.fn(_ctx(db, p, station_id, date_from, date_to, period))
    if format == "json":
        return to_json(defn, res)
    write_log(db, p.actor, "report_export", "Report", key, station_id, detail={"format": format, "rows": len(res.rows)})
    db.commit()
    if format == "xlsx":
        return Response(to_xlsx(defn, res), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f"attachment; filename={key}.xlsx"})
    return Response(to_pdf(defn, res), media_type="application/pdf", headers={"Content-Disposition": f"attachment; filename={key}.pdf"})


@router.post("/muster_roll/generate")
def generate_muster(period: str, station_id: uuid.UUID | None = None, db: Session = Depends(get_db),
                    p: Principal = Depends(require("reports.muster_generate"))):
    """Persists MusterRollEntry rows for the period (idempotent upsert)."""
    c = _ctx(db, p, station_id, None, None, period)
    n = persist_muster(c, period)
    write_log(db, p.actor, "muster_generate", "MusterRoll", period, station_id, detail={"entries": n})
    db.commit()
    return {"period": period, "entries": n}

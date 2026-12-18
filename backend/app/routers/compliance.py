"""Compliance alerts (raised nightly by automation_service) and automation job status / run-now."""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import automation_service
from app.audit import write_log
from app.db import get_db
from app.deps import Principal, require
from app.models import ComplianceAlert, Staff, Station

router = APIRouter(prefix="/api", tags=["compliance"])

KIND_LABELS = {
    "doc_expired": "Document expired", "doc_expiring": "Document expiring", "doc_rejected": "Document rejected",
    "kyc_pending": "KYC pending", "no_face": "No face enrolled", "repeat_absence": "Repeated absence",
    "repetitive_shift": "Repetitive shift", "repetitive_nozzle": "Repetitive nozzle", "audit_missed": "Missed spot checks",
    "deletion_request": "Account deletion request",
}


def _alert(a: ComplianceAlert, staff: Staff | None, station: Station | None) -> dict:
    return {"id": str(a.id), "kind": a.kind, "kind_label": KIND_LABELS.get(a.kind, a.kind), "severity": a.severity,
            "title": a.title, "detail": a.detail, "status": a.status, "first_seen": a.first_seen, "last_seen": a.last_seen,
            "resolved_by": a.resolved_by, "resolved_at": a.resolved_at, "note": a.note,
            "staff": {"id": str(staff.id), "name": staff.name, "employee_code": staff.employee_code} if staff else None,
            "station_name": station.name if station else None}


@router.get("/compliance/alerts")
def list_alerts(status: str = Query("open", pattern="^(open|resolved|cleared|all)$"), kind: str | None = None,
                station_id: uuid.UUID | None = None, limit: int = Query(300, le=2000), db: Session = Depends(get_db),
                p: Principal = Depends(require("reports.read"))):
    q = (db.query(ComplianceAlert, Staff, Station).outerjoin(Staff, Staff.id == ComplianceAlert.staff_id)
         .outerjoin(Station, Station.id == ComplianceAlert.station_id))
    f = p.scope.station_filter(ComplianceAlert.station_id)
    if f is not None:
        q = q.filter(f)
    if status != "all":
        q = q.filter(ComplianceAlert.status == status)
    if kind:
        q = q.filter(ComplianceAlert.kind == kind)
    if station_id:
        p.scope.require_station(station_id)
        q = q.filter(ComplianceAlert.station_id == station_id)
    rows = q.order_by(ComplianceAlert.last_seen.desc(), ComplianceAlert.severity).limit(limit).all()
    items = [_alert(a, s, st) for a, s, st in rows]
    counts: dict = {}
    for i in items:
        counts[i["kind"]] = counts.get(i["kind"], 0) + 1
    return {"items": items, "counts": counts, "kinds": KIND_LABELS}


class ResolveIn(BaseModel):
    note: str = Field(min_length=3, max_length=500)


@router.post("/compliance/alerts/{alert_id}/resolve")
def resolve(alert_id: uuid.UUID, body: ResolveIn, db: Session = Depends(get_db), p: Principal = Depends(require("staff.blacklist"))):
    a = db.get(ComplianceAlert, alert_id)
    if not a or (a.station_id and not p.scope.allows_station(a.station_id)):
        raise HTTPException(404, "Alert not found")
    if a.status != "open":
        raise HTTPException(409, f"Alert is already {a.status}")
    a.status, a.note, a.resolved_by, a.resolved_at = "resolved", body.note, p.actor[:64], datetime.now(timezone.utc)
    write_log(db, p.actor, "compliance_resolve", "ComplianceAlert", a.id, a.station_id, body.note, {"kind": a.kind})
    db.commit()
    return {"status": a.status}


@router.get("/automation/status")
def automation_status(db: Session = Depends(get_db), _: Principal = Depends(require("reports.read"))):
    return automation_service.status(db)


@router.post("/automation/{job}/run")
def automation_run(job: str, db: Session = Depends(get_db), p: Principal = Depends(require("settings.manage"))):
    if job not in automation_service.jobs():
        raise HTTPException(404, "Unknown job")
    res = automation_service.run_job(db, job)
    write_log(db, p.actor, "automation_run", "Job", job, detail=res)
    db.commit()
    return {"job": job, "result": res}

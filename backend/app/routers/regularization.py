"""Dashboard view of attendance regularization requests."""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import leave_service as ls
from app import regularization_service as rs
from app.db import get_db
from app.deps import Principal, get_principal, require, scoped_staff
from app.models import RegularizationRequest, Staff

router = APIRouter(prefix="/api/regularizations", tags=["regularization"])


@router.get("")
def list_requests(status: str | None = None, station_id: uuid.UUID | None = None, limit: int = Query(200, le=1000),
                  db: Session = Depends(get_db), p: Principal = Depends(require("attendance.read"))):
    allowed = scoped_staff(db, p).with_entities(Staff.id)
    q = (db.query(RegularizationRequest, Staff).join(Staff, Staff.id == RegularizationRequest.staff_id)
         .filter(RegularizationRequest.staff_id.in_(allowed.statement)))
    if status:
        q = q.filter(RegularizationRequest.status == status)
    if station_id:
        p.scope.require_station(station_id)
        q = q.filter(RegularizationRequest.station_id == station_id)
    rows = q.order_by(RegularizationRequest.created_at.desc()).limit(limit).all()
    return [{**rs.reg_dict(db, r, s), "can_decide": r.status == "pending" and ls.can_decide(db, p, r, s)} for r, s in rows]


class DecideIn(BaseModel):
    status: str = Field(pattern="^(approved|rejected)$")
    reason: str | None = Field(default=None, max_length=256)


@router.post("/{req_id}/decide")
def decide(req_id: uuid.UUID, body: DecideIn, db: Session = Depends(get_db), p: Principal = Depends(get_principal)):
    r = db.get(RegularizationRequest, req_id)
    if not r:
        raise HTTPException(404, "Request not found")
    rs.decide(db, p, r, body.status, body.reason)
    db.commit()
    return rs.reg_dict(db, r)

import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import holiday_service as hs
from app.audit import write_log
from app.db import get_db
from app.deps import Principal, get_principal, require_user
from app.models import Holiday, Region

router = APIRouter(prefix="/api/holidays", tags=["holidays"])


@router.get("")
def list_holidays(year: int = Query(default_factory=lambda: date.today().year, ge=2000, le=2100),
                  region_id: uuid.UUID | None = None, db: Session = Depends(get_db), _: Principal = Depends(get_principal)):
    """All holidays of the year (region_id given: national + that region's only)."""
    q = db.query(Holiday).filter(Holiday.date >= date(year, 1, 1), Holiday.date <= date(year, 12, 31))
    if region_id:
        rows = hs.for_region(db, region_id, date(year, 1, 1), date(year, 12, 31))
    else:
        rows = q.order_by(Holiday.date).all()
    return [hs.holiday_dict(db, h) for h in rows]


class HolidayIn(BaseModel):
    date: date
    name: str = Field(min_length=2, max_length=96)
    kind: str = Field(default="national", pattern="^(national|festival|regional|company)$")
    region_id: uuid.UUID | None = None


@router.post("", status_code=201)
def add_holiday(body: HolidayIn, db: Session = Depends(get_db), p: Principal = Depends(require_user("settings.manage"))):
    if body.region_id and not db.get(Region, body.region_id):
        raise HTTPException(422, "Unknown region")
    same = db.query(Holiday).filter(Holiday.date == body.date)
    same = same.filter(Holiday.region_id.is_(None)) if body.region_id is None else same.filter(Holiday.region_id == body.region_id)
    if same.first():  # explicit check: the unique constraint treats NULL regions as distinct
        raise HTTPException(409, "A holiday already exists on that date for that region")
    h = Holiday(**body.model_dump())
    db.add(h)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A holiday already exists on that date for that region")
    write_log(db, p.actor, "holiday_add", "Holiday", h.id, detail={"date": str(h.date), "name": h.name})
    db.commit()
    return hs.holiday_dict(db, h)


@router.delete("/{holiday_id}")
def delete_holiday(holiday_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_user("settings.manage"))):
    """Leave already applied keeps its frozen day count."""
    h = db.get(Holiday, holiday_id)
    if not h:
        raise HTTPException(404, "Holiday not found")
    write_log(db, p.actor, "holiday_delete", "Holiday", h.id, detail={"date": str(h.date), "name": h.name})
    db.delete(h)
    db.commit()
    return {"deleted": True}

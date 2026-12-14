"""Holiday calendar. A holiday applies to all stations (region_id NULL) or to one region's stations."""
from datetime import date, timedelta

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models import Holiday, Region, Staff, Station


def for_region(db: Session, region_id, start: date, end: date) -> list[Holiday]:
    return (db.query(Holiday)
            .filter(Holiday.date >= start, Holiday.date <= end,
                    or_(Holiday.region_id.is_(None), Holiday.region_id == region_id))
            .order_by(Holiday.date).all())


def for_staff(db: Session, staff: Staff, start: date, end: date) -> list[Holiday]:
    st = db.get(Station, staff.station_id)
    return for_region(db, st.region_id if st else None, start, end)


def holiday_dates(db: Session, staff: Staff, start: date, end: date) -> set[date]:
    return {h.date for h in for_staff(db, staff, start, end)}


def working_days(db: Session, staff: Staff, start: date, end: date) -> float:
    """Leave days in [start, end]: calendar days minus holidays."""
    if end < start:
        return 0.0
    hol = holiday_dates(db, staff, start, end)
    n = (end - start).days + 1
    return float(n - sum(1 for i in range(n) if start + timedelta(days=i) in hol))


def holiday_dict(db: Session, h: Holiday) -> dict:
    region = db.get(Region, h.region_id) if h.region_id else None
    return {"id": str(h.id), "date": h.date, "name": h.name, "kind": h.kind,
            "region_id": str(h.region_id) if h.region_id else None, "region_name": region.name if region else "All regions",
            "weekday": h.date.strftime("%A")}

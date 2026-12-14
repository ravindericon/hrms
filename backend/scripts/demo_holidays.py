"""Demo holiday calendar (all regions). Idempotent. NOT an official list - replace with IGL's notified holidays
from Configuration -> Holidays.

    .venv/bin/python -m scripts.demo_holidays
"""
from datetime import date

from app.db import SessionLocal
from app.models import Holiday

DEMO = [
    (date(2026, 1, 26), "Republic Day", "national"),
    (date(2026, 3, 4), "Holi", "festival"),
    (date(2026, 4, 3), "Good Friday", "festival"),
    (date(2026, 8, 15), "Independence Day", "national"),
    (date(2026, 10, 2), "Gandhi Jayanti", "national"),
    (date(2026, 10, 20), "Dussehra", "festival"),
    (date(2026, 11, 8), "Diwali", "festival"),
    (date(2026, 11, 24), "Guru Nanak Jayanti", "festival"),
    (date(2026, 12, 25), "Christmas", "festival"),
    (date(2027, 1, 1), "New Year (company holiday)", "company"),
    (date(2027, 1, 26), "Republic Day", "national"),
    (date(2027, 3, 26), "Good Friday", "festival"),
    (date(2027, 8, 15), "Independence Day", "national"),
    (date(2027, 10, 2), "Gandhi Jayanti", "national"),
    (date(2027, 12, 25), "Christmas", "festival"),
]


def main() -> None:
    with SessionLocal() as db:
        added = 0
        for d, name, kind in DEMO:
            if not db.query(Holiday).filter(Holiday.date == d, Holiday.region_id.is_(None)).first():
                db.add(Holiday(date=d, name=name, kind=kind))
                added += 1
        db.commit()
        print(f"Added {added} holiday(s); {db.query(Holiday).count()} in total")


if __name__ == "__main__":
    main()

"""Company feed: event posts generated once a day (birthdays, work anniversaries, new joiners, holidays) +
HR announcements, with reactions and comments.

Birthdays come from the staff field `date_of_birth`, anniversaries / new joiners from `joining_date`
(both admin-configurable staff fields, values in Staff.custom_fields). Only the day and month of a birth date are
ever shown to colleagues - never the year."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.models import FeedComment, FeedPost, FeedReaction, Holiday, Staff, User

IST = ZoneInfo("Asia/Kolkata")
REACTIONS = ("like", "celebrate", "love")
_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December"]


def _d(v) -> date | None:
    try:
        return date.fromisoformat(v) if v else None
    except (TypeError, ValueError):
        return None


def birthday(s: Staff) -> date | None:
    return _d((s.custom_fields or {}).get("date_of_birth"))


def joined(s: Staff) -> date | None:
    return _d((s.custom_fields or {}).get("joining_date"))


def _same_day(born: date, d: date) -> bool:
    if born.month == 2 and born.day == 29 and not _is_leap(d.year):
        return d.month == 2 and d.day == 28
    return (born.month, born.day) == (d.month, d.day)


def _is_leap(y: int) -> bool:
    return y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)


def _first_name(s: Staff) -> str:
    return s.name.split()[0]


def generate_for_day(db: Session, d: date) -> int:
    """Create the event posts for day d (idempotent). Returns how many were added."""
    added = 0
    existing = {(p.kind, p.staff_id) for p in db.query(FeedPost).filter(FeedPost.event_date == d)}
    staff = db.query(Staff).filter(Staff.status == "active").all()

    def add(kind, s, title, body, meta=None):
        nonlocal added
        key = (kind, s.id if s else None)
        if key in existing:
            return
        db.add(FeedPost(kind=kind, staff_id=s.id if s else None, event_date=d, title=title, body=body, meta=meta or {},
                        created_at=datetime.combine(d, datetime.min.time(), tzinfo=IST) + timedelta(hours=7)))
        existing.add(key)
        added += 1

    for s in staff:
        b = birthday(s)
        if b and _same_day(b, d):
            add("birthday", s, f"Happy Birthday, {s.name}! 🎂",
                f"Wishing {_first_name(s)} a wonderful year ahead. Drop your wishes below!")
        j = joined(s)
        if j and j < d and _same_day(j, d):
            years = d.year - j.year
            add("anniversary", s, f"{s.name} completes {years} year{'s' if years > 1 else ''} with us! 🎉",
                f"Congratulations {_first_name(s)} on {years} year{'s' if years > 1 else ''} with the team.", {"years": years})
        if j == d:
            role = (s.custom_fields or {}).get("designation")
            add("new_joiner", s, f"Welcome aboard, {s.name}! 👋",
                f"{_first_name(s)} joins us{' as ' + role if role else ''} today. Say hello!")
    for h in db.query(Holiday).filter(Holiday.date == d).all():
        if ("holiday", None) not in existing:
            add("holiday", None, f"Happy {h.name}! 🪔" if h.kind == "festival" else f"{h.name}",
                f"Today is a holiday{'' if not h.region_id else ' in some regions'}. Enjoy the day with your family!")
    return added


def tick(db: Session, now: datetime | None = None) -> int:
    today = (now or datetime.now(IST)).astimezone(IST).date()
    n = generate_for_day(db, today)
    if n:
        db.commit()
    return n


def upcoming(db: Session, days: int = 14, today: date | None = None) -> list[dict]:
    today = today or datetime.now(IST).date()
    out = []
    for s in db.query(Staff).filter(Staff.status == "active").all():
        for kind, base in (("birthday", birthday(s)), ("anniversary", joined(s))):
            if not base:
                continue
            for i in range(1, days + 1):
                d = today + timedelta(days=i)
                if _same_day(base, d) and (kind == "birthday" or base.year < d.year):
                    out.append({"kind": kind, "date": d, "in_days": i, "staff": person_mini(s),
                                "years": d.year - base.year if kind == "anniversary" else None})
                    break
    return sorted(out, key=lambda x: x["in_days"])


def person_mini(s: Staff | None) -> dict | None:
    if not s:
        return None
    cf = s.custom_fields or {}
    return {"id": str(s.id), "name": s.name, "designation": cf.get("designation"), "department": cf.get("department")}


def post_dict(db: Session, p: FeedPost, me_id, reactions: dict | None = None, mine: str | None = None,
              comments: int | None = None) -> dict:
    s = db.get(Staff, p.staff_id) if p.staff_id else None
    author = None
    if p.kind == "announcement":
        u = db.query(User).filter(User.id == p.created_by).first() if p.created_by != "system" else None
        author = u.name if u else "HR"
    return {"id": str(p.id), "kind": p.kind, "title": p.title, "body": p.body, "event_date": p.event_date,
            "created_at": p.created_at, "pinned": p.pinned, "meta": p.meta or {}, "staff": person_mini(s),
            "author": author, "reactions": reactions or {}, "my_reaction": mine, "comment_count": comments or 0}


def comment_dict(db: Session, c: FeedComment) -> dict:
    u = db.get(User, c.user_id)
    s = db.query(Staff).filter(Staff.user_id == c.user_id).first()
    return {"id": str(c.id), "text": c.text, "created_at": c.created_at, "user_id": str(c.user_id),
            "name": u.name if u else "Someone", "designation": (s.custom_fields or {}).get("designation") if s else None}


def reactions_for(db: Session, post_ids: list, user_id) -> tuple[dict, dict]:
    counts: dict = {}
    mine: dict = {}
    for r in db.query(FeedReaction).filter(FeedReaction.post_id.in_(post_ids)).all():
        counts.setdefault(r.post_id, {}).setdefault(r.reaction, 0)
        counts[r.post_id][r.reaction] += 1
        if r.user_id == user_id:
            mine[r.post_id] = r.reaction
    return counts, mine


def birthday_label(b: date | None) -> str | None:
    return f"{b.day} {_MONTHS[b.month - 1]}" if b else None

"""Company feed + people directory, for every logged-in user (employees, managers, HR)."""
import uuid
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app import feed_service as fs
from app.audit import write_log
from app.db import get_db
from app.deps import Principal, require_user
from app.models import (AttendanceEvent, FeedComment, FeedPost, FeedReaction, LeaveRequest, Staff, Station, User)

router = APIRouter(prefix="/api", tags=["feed"])


@router.get("/feed")
def feed(before: datetime | None = None, limit: int = Query(20, ge=1, le=50), db: Session = Depends(get_db),
         p: Principal = Depends(require_user())):
    """Newest first; pinned announcements on top of the first page. Page with ?before=<created_at of last post>."""
    q = db.query(FeedPost)
    if before:
        q = q.filter(FeedPost.created_at < before, FeedPost.pinned.is_(False))
    rows = q.order_by(FeedPost.pinned.desc() if not before else FeedPost.created_at.desc(),
                      FeedPost.created_at.desc()).limit(limit).all()
    ids = [r.id for r in rows]
    counts, mine = fs.reactions_for(db, ids, p.user.id)
    ccount = dict(db.query(FeedComment.post_id, func.count()).filter(FeedComment.post_id.in_(ids))
                  .group_by(FeedComment.post_id).all()) if ids else {}
    items = [fs.post_dict(db, r, p.user.id, counts.get(r.id), mine.get(r.id), ccount.get(r.id)) for r in rows]
    unpinned = [r for r in rows if not r.pinned]
    return {"items": items, "next_before": unpinned[-1].created_at if len(rows) == limit and unpinned else None,
            "upcoming": fs.upcoming(db) if not before else []}


class ReactIn(BaseModel):
    reaction: str | None = Field(default="like", pattern="^(like|celebrate|love)$")


@router.post("/feed/{post_id}/react")
def react(post_id: uuid.UUID, body: ReactIn, db: Session = Depends(get_db), p: Principal = Depends(require_user())):
    """Set my reaction (same reaction again or null = remove)."""
    post = db.get(FeedPost, post_id)
    if not post:
        raise HTTPException(404, "Post not found")
    r = db.query(FeedReaction).filter(FeedReaction.post_id == post_id, FeedReaction.user_id == p.user.id).first()
    if r and (body.reaction is None or r.reaction == body.reaction):
        db.delete(r)
    elif r:
        r.reaction = body.reaction
    elif body.reaction:
        db.add(FeedReaction(post_id=post_id, user_id=p.user.id, reaction=body.reaction))
    db.commit()
    counts, mine = fs.reactions_for(db, [post_id], p.user.id)
    return {"reactions": counts.get(post_id, {}), "my_reaction": mine.get(post_id)}


@router.get("/feed/{post_id}/comments")
def comments(post_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_user())):
    if not db.get(FeedPost, post_id):
        raise HTTPException(404, "Post not found")
    rows = db.query(FeedComment).filter(FeedComment.post_id == post_id).order_by(FeedComment.created_at).all()
    return [{**fs.comment_dict(db, c), "mine": c.user_id == p.user.id} for c in rows]


class CommentIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)


@router.post("/feed/{post_id}/comments", status_code=201)
def add_comment(post_id: uuid.UUID, body: CommentIn, db: Session = Depends(get_db), p: Principal = Depends(require_user())):
    if not db.get(FeedPost, post_id):
        raise HTTPException(404, "Post not found")
    text = body.text.strip()
    if not text:
        raise HTTPException(422, "Write something")
    c = FeedComment(post_id=post_id, user_id=p.user.id, text=text)
    db.add(c)
    db.commit()
    return {**fs.comment_dict(db, c), "mine": True}


@router.delete("/feed/comments/{comment_id}")
def delete_comment(comment_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_user())):
    c = db.get(FeedComment, comment_id)
    if not c or (c.user_id != p.user.id and not p.can("feed.post")):
        raise HTTPException(404, "Comment not found")
    db.delete(c)
    db.commit()
    return {"deleted": True}


class AnnouncementIn(BaseModel):
    title: str = Field(min_length=3, max_length=160)
    body: str = Field(default="", max_length=4000)
    pinned: bool = False


@router.post("/feed", status_code=201)
def announce(body: AnnouncementIn, db: Session = Depends(get_db), p: Principal = Depends(require_user("feed.post"))):
    post = FeedPost(kind="announcement", event_date=date.today(), title=body.title.strip(), body=body.body.strip(),
                    pinned=body.pinned, created_by=str(p.user.id), created_at=datetime.now(timezone.utc))
    db.add(post)
    db.flush()
    write_log(db, p.actor, "feed_announcement", "FeedPost", post.id, None, body.title)
    db.commit()
    return fs.post_dict(db, post, p.user.id)


class PinIn(BaseModel):
    pinned: bool


@router.patch("/feed/{post_id}")
def pin(post_id: uuid.UUID, body: PinIn, db: Session = Depends(get_db), p: Principal = Depends(require_user("feed.post"))):
    post = db.get(FeedPost, post_id)
    if not post:
        raise HTTPException(404, "Post not found")
    post.pinned = body.pinned
    db.commit()
    return fs.post_dict(db, post, p.user.id)


@router.delete("/feed/{post_id}")
def delete_post(post_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_user("feed.post"))):
    post = db.get(FeedPost, post_id)
    if not post:
        raise HTTPException(404, "Post not found")
    write_log(db, p.actor, "feed_post_delete", "FeedPost", post.id, None, post.title)
    db.delete(post)
    db.commit()
    return {"deleted": True}


# ---------------------------------------------------------------- people directory
def _today_status(db: Session, s: Staff) -> str | None:
    today = date.today()
    if db.query(LeaveRequest).filter(LeaveRequest.staff_id == s.id, LeaveRequest.status == "approved",
                                     LeaveRequest.start_date <= today, LeaveRequest.end_date >= today).first():
        return "on_leave"
    last = (db.query(AttendanceEvent).filter(AttendanceEvent.staff_id == s.id, AttendanceEvent.status == "accepted",
                                             AttendanceEvent.captured_at_local >= datetime.combine(today, datetime.min.time()))
            .order_by(AttendanceEvent.captured_at_utc.desc()).first())
    if last:
        return "in_office" if last.punch_type == "in" else "left_for_day"
    return None


def _card(db: Session, s: Staff, st: Station | None = None) -> dict:
    st = st or db.get(Station, s.station_id)
    cf = s.custom_fields or {}
    return {"id": str(s.id), "name": s.name, "employee_code": s.employee_code, "designation": cf.get("designation"),
            "department": cf.get("department"), "branch": st.name if st else None}


@router.get("/directory")
def directory(q: str | None = None, department: str | None = None, branch_id: uuid.UUID | None = None,
              limit: int = Query(100, le=500), db: Session = Depends(get_db), _: Principal = Depends(require_user())):
    """Everyone in the company who is active (no salary, documents or personal data here)."""
    query = db.query(Staff, Station).join(Station, Station.id == Staff.station_id).filter(Staff.status == "active")
    if q:
        like = f"%{q.strip()}%"
        query = query.filter(or_(Staff.name.ilike(like), Staff.employee_code.ilike(like),
                                 Staff.custom_fields["designation"].astext.ilike(like),
                                 Staff.custom_fields["department"].astext.ilike(like)))
    if department:
        query = query.filter(Staff.custom_fields["department"].astext == department)
    if branch_id:
        query = query.filter(Staff.station_id == branch_id)
    rows = query.order_by(Staff.name).limit(limit).all()
    depts = sorted({(s.custom_fields or {}).get("department") for s in db.query(Staff).filter(Staff.status == "active")} - {None})
    return {"items": [_card(db, s, st) for s, st in rows], "departments": depts,
            "branches": [{"id": str(b.id), "name": b.name} for b in db.query(Station).order_by(Station.name)]}


@router.get("/directory/{staff_id}")
def profile(staff_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_user())):
    s = db.get(Staff, staff_id)
    if not s or s.status != "active":
        raise HTTPException(404, "Employee not found")
    u = db.get(User, s.user_id) if s.user_id else None
    mgr = db.get(User, s.manager_user_id) if s.manager_user_id else None
    mgr_staff = db.query(Staff).filter(Staff.user_id == mgr.id).first() if mgr else None
    reports = (db.query(Staff).filter(Staff.manager_user_id == s.user_id, Staff.status == "active").order_by(Staff.name).all()
               if s.user_id else [])
    j = fs.joined(s)
    today = date.today()
    years = (today.year - j.year - ((today.month, today.day) < (j.month, j.day))) if j else None
    return {**_card(db, s), "email": u.email if u else None, "phone": s.contact_number,
            "birthday": fs.birthday_label(fs.birthday(s)), "joining_date": j, "years_with_us": years,
            "manager": (_card(db, mgr_staff) if mgr_staff else ({"id": None, "name": mgr.name} if mgr else None)),
            "team": [_card(db, r) for r in reports], "today": _today_status(db, s),
            "is_me": p.user is not None and s.user_id == p.user.id}

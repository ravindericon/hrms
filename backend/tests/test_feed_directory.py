"""Company feed (daily event posts, announcements, reactions, comments) and the people directory."""
from datetime import date, timedelta

from sqlalchemy.orm.attributes import flag_modified

from app import feed_service
from app.db import SessionLocal
from app.models import FeedPost, Staff
from tests.test_leave_manager import _staff_login


def test_daily_posts_are_generated_once(world):
    d = date(2030, 5, 17)
    with SessionLocal() as db:
        s = db.get(Staff, world.staff["a1"].id)
        s.custom_fields = {**(s.custom_fields or {}), "date_of_birth": "1995-05-17", "joining_date": "2027-05-17"}
        flag_modified(s, "custom_fields")
        b = db.get(Staff, world.staff["b1"].id)
        b.custom_fields = {**(b.custom_fields or {}), "joining_date": "2030-05-17"}
        flag_modified(b, "custom_fields")
        db.commit()
        assert feed_service.generate_for_day(db, d) == 3
        db.commit()
        assert feed_service.generate_for_day(db, d) == 0          # idempotent
        kinds = sorted(p.kind for p in db.query(FeedPost).filter(FeedPost.event_date == d))
        assert kinds == ["anniversary", "birthday", "new_joiner"]
        ann = db.query(FeedPost).filter(FeedPost.kind == "anniversary").one()
        assert ann.meta["years"] == 3
        up = feed_service.upcoming(db, 14, today=d - timedelta(days=2))
        assert {(u["kind"], u["in_days"]) for u in up} >= {("birthday", 2), ("anniversary", 2)}


def test_feed_reactions_comments_and_announcements(client, world, auth):
    me = _staff_login(client, world, auth)
    admin = auth("admin@t.io")
    assert client.post("/api/feed", headers=me, json={"title": "Hi all"}).status_code == 403
    post = client.post("/api/feed", headers=admin, json={"title": "Town hall", "body": "Friday 4 PM", "pinned": True}).json()
    feed = client.get("/api/feed", headers=me).json()
    assert feed["items"][0]["id"] == post["id"] and feed["items"][0]["author"] == "admin"
    r = client.post(f"/api/feed/{post['id']}/react", headers=me, json={"reaction": "celebrate"}).json()
    assert r == {"reactions": {"celebrate": 1}, "my_reaction": "celebrate"}
    r = client.post(f"/api/feed/{post['id']}/react", headers=me, json={"reaction": "celebrate"}).json()
    assert r == {"reactions": {}, "my_reaction": None}                 # same again = remove
    c = client.post(f"/api/feed/{post['id']}/comments", headers=me, json={"text": "See you there"}).json()
    assert c["mine"] and client.get(f"/api/feed/{post['id']}/comments", headers=admin).json()[0]["mine"] is False
    assert client.delete(f"/api/feed/comments/{c['id']}", headers=auth("op1@t.io")).status_code == 404  # not theirs
    assert client.delete(f"/api/feed/comments/{c['id']}", headers=me).json()["deleted"]
    assert client.delete(f"/api/feed/{post['id']}", headers=admin).json()["deleted"]


def test_directory_search_and_profile(client, world, auth):
    me = _staff_login(client, world, auth)
    with SessionLocal() as db:
        s = db.get(Staff, world.staff["a2"].id)
        s.custom_fields = {"designation": "Sales Lead", "department": "Sales", "date_of_birth": "1990-03-09"}
        flag_modified(s, "custom_fields")
        db.commit()
    d = client.get("/api/directory", headers=me, params={"q": "sales"}).json()
    assert [x["name"] for x in d["items"]] == ["a2"] and "Sales" in d["departments"]
    prof = client.get(f"/api/directory/{world.staff['a2'].id}", headers=me).json()
    assert prof["birthday"] == "9 March" and "salary" not in prof and "documents" not in prof
    mine = client.get(f"/api/directory/{world.staff['a1'].id}", headers=me).json()
    assert mine["is_me"] is True and mine["email"] == "a1@app.io"

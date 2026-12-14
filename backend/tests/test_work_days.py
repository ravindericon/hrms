"""Worked-time pairing used by the user app (/api/me, /api/me/attendance)."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.routers.me import work_days

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)
IST = timedelta(hours=5, minutes=30)


def ev(kind: str, utc: datetime, status: str = "accepted"):
    return SimpleNamespace(punch_type=kind, captured_at_utc=utc, captured_at_local=(utc + IST).replace(tzinfo=None),
                           status=status)


def test_pairs_in_out_and_ignores_rejected():
    t = NOW - timedelta(hours=10)
    days = work_days([ev("in", t), ev("out", t + timedelta(hours=4), "rejected"), ev("out", t + timedelta(hours=8))], NOW)
    assert len(days) == 1 and days[0]["worked_seconds"] == 8 * 3600 and days[0]["sessions"] == 1
    assert days[0]["open_since"] is None and not days[0]["missing_out"]


def test_open_session_and_two_sessions_same_day():
    t = NOW - timedelta(hours=6)
    days = work_days([ev("in", t), ev("out", t + timedelta(hours=2)), ev("in", t + timedelta(hours=3))], NOW)
    assert days[0]["worked_seconds"] == 2 * 3600 and days[0]["open_since"] == t + timedelta(hours=3)


def test_night_shift_counts_on_start_day():
    start = datetime(2026, 11, 22, 15, 30, tzinfo=timezone.utc)  # 21:00 IST on the 22nd
    days = work_days([ev("in", start), ev("out", start + timedelta(hours=9))], NOW)
    assert [d["date"] for d in days] == ["2026-11-22"] and days[0]["worked_seconds"] == 9 * 3600


def test_stale_in_is_missing_out_not_counted():
    days = work_days([ev("in", NOW - timedelta(hours=30))], NOW)
    assert days[0]["missing_out"] and days[0]["open_since"] is None and days[0]["worked_seconds"] == 0

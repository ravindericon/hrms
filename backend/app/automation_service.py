"""Nightly automation (SOW: muster roll, shift scheduling, nozzle allotment, compliance checks).

`tick()` is called by the in-process scheduler every few minutes; each job runs at most once per IST day (tracked in
`job_runs`). `run_job(name)` runs one job now (dashboard "Run now").

Jobs
  roster      branches whose roster policy has auto_generate keep shifts + nozzles generated `horizon_days` ahead
  muster      on/after the 1st, the previous month's muster roll is saved for every branch (idempotent)
  compliance  raises / clears ComplianceAlert rows (documents, absences, repetitive duty, KYC, missed spot checks)
"""
import logging
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app import roster_service, settings_service
from app.deps import Principal
from app.models import (AuditAttendanceRequest, ComplianceAlert, FaceTemplate, JobRun, RosterPolicy, Staff, StaffDocument,
                        Station)
from app.rbac import Scope

IST = ZoneInfo("Asia/Kolkata")
logger = logging.getLogger("hrms.automation")
JOBS = ("roster", "muster", "compliance")
SYSTEM = Principal(scope=Scope(is_global=True), caps=set(), user=None)


def today_ist(now: datetime | None = None) -> date:
    return (now or datetime.now(timezone.utc)).astimezone(IST).date()


# ---------------------------------------------------------------- roster + nozzles
def job_roster(db: Session, today: date) -> dict:
    out = {"branches": 0, "assignments": 0, "nozzles": 0, "errors": []}
    for pol in db.query(RosterPolicy).filter(RosterPolicy.active.is_(True), RosterPolicy.auto_generate.is_(True)).all():
        st = db.get(Station, pol.station_id)
        if not st or st.status != "active":
            continue
        try:
            res = roster_service.generate_roster(db, st, today + timedelta(days=1), today + timedelta(days=pol.horizon_days), pol)
            db.commit()
        except ValueError as e:
            db.rollback()
            out["errors"].append(f"{st.code}: {e}")
            continue
        out["branches"] += 1
        out["assignments"] += res["created"]
        out["nozzles"] += res["nozzles_allotted"]
    return out


# ---------------------------------------------------------------- muster roll
def job_muster(db: Session, today: date) -> dict:
    from app.reports.definitions import Ctx, persist_muster
    first = today.replace(day=1)
    period = (first - timedelta(days=1)).strftime("%Y-%m")
    c = Ctx(db, SYSTEM, None, first - timedelta(days=1), first - timedelta(days=1), period)
    n = persist_muster(c, period)
    db.commit()
    return {"period": period, "rows": n}


# ---------------------------------------------------------------- compliance
def _raise(found: dict, key: str, kind: str, severity: str, title: str, staff: Staff | None = None, station_id=None,
           **detail) -> None:
    found[key] = {"kind": kind, "severity": severity, "title": title, "staff_id": staff.id if staff else None,
                  "station_id": staff.station_id if staff else station_id, "detail": detail}


def _absence_runs(db: Session, staff: list[Staff], today: date, min_days: int, found: dict) -> None:
    """Staff absent (no punch, no leave, not a holiday/off day) on >= min_days consecutive working days, ending recently."""
    from app.attendance_rules import month_calendar
    months = {today.replace(day=1), (today.replace(day=1) - timedelta(days=1)).replace(day=1)}
    for s in staff:
        days = []
        for m in sorted(months):
            cal = month_calendar(db, s, m.year, m.month, now=datetime.combine(today, datetime.min.time(), tzinfo=IST))
            days += [d for d in cal["days"] if date.fromisoformat(str(d["date"])) < today]
        run, best = [], []
        for d in days:
            st = d["status"]
            if st == "absent":
                run.append(str(d["date"]))
            elif st in ("present", "half_day", "leave", "missing_punch", "in_progress"):
                run = []
            # holidays / weekly offs neither break nor extend a run
            if len(run) > len(best):
                best = list(run)
        if len(best) >= min_days and date.fromisoformat(best[-1]) >= today - timedelta(days=7):
            _raise(found, f"absent:{s.id}:{best[0]}", "repeat_absence", "high",
                   f"{s.name} absent {len(best)} working days in a row", s, start=best[0], end=best[-1], days=len(best))


def job_compliance(db: Session, today: date) -> dict:
    found: dict[str, dict] = {}
    warn_days = int(settings_service.get(db, "doc_expiry_warn_days"))
    active = db.query(Staff).filter(Staff.status == "active").all()
    by_id = {s.id: s for s in db.query(Staff).all()}

    # 1. statutory documents expired / expiring
    for d in db.query(StaffDocument).filter(StaffDocument.expiry_date.isnot(None)).all():
        s = by_id.get(d.staff_id)
        if not s or s.status in ("inactive",):
            continue
        if d.expiry_date < today:
            _raise(found, f"doc_expired:{d.id}", "doc_expired", "high", f"{s.name}: {d.doc_type} expired on {d.expiry_date}",
                   s, doc_id=str(d.id), doc_type=d.doc_type, expiry=str(d.expiry_date))
        elif d.expiry_date <= today + timedelta(days=warn_days):
            _raise(found, f"doc_expiring:{d.id}", "doc_expiring", "medium",
                   f"{s.name}: {d.doc_type} expires on {d.expiry_date}", s, doc_id=str(d.id), doc_type=d.doc_type,
                   expiry=str(d.expiry_date))
    # 2. rejected KYC documents not yet replaced
    for d in db.query(StaffDocument).filter(StaffDocument.status == "rejected").all():
        s = by_id.get(d.staff_id)
        if s and s.status != "inactive":
            _raise(found, f"doc_rejected:{d.id}", "doc_rejected", "medium", f"{s.name}: {d.doc_type} was rejected - needs re-upload",
                   s, doc_id=str(d.id), doc_type=d.doc_type)
    # 3. joiners stuck in KYC
    stale = int(settings_service.get(db, "kyc_pending_alert_days"))
    for s in db.query(Staff).filter(Staff.status == "pending_kyc").all():
        age = (today - s.created_at.astimezone(IST).date()).days
        if age >= stale:
            _raise(found, f"kyc_pending:{s.id}", "kyc_pending", "medium", f"{s.name} waiting for KYC for {age} days", s, days=age)
    # 4. active staff who cannot punch (no face)
    with_face = {t.staff_id for t in db.query(FaceTemplate.staff_id).all()}
    for s in active:
        if s.id not in with_face:
            _raise(found, f"no_face:{s.id}", "no_face", "medium", f"{s.name} is active but has no face enrolled", s)
    # 5. repeated absences
    _absence_runs(db, active, today, int(settings_service.get(db, "absence_alert_days")), found)
    # 6. repetitive shift / nozzle over the last 30 days
    lo = today - timedelta(days=30)
    for sid, shift_id, n, a, b in roster_service.repetitive_shifts(db, None, lo, today,
                                                                   int(settings_service.get(db, "repetitive_shift_threshold"))):
        if (s := by_id.get(sid)) and s.status == "active":
            _raise(found, f"rep_shift:{sid}:{a}", "repetitive_shift", "low", f"{s.name} on the same shift for {n} days", s,
                   start=str(a), end=str(b), days=n)
    for sid, nozzle, n, a, b in roster_service.repetitive_nozzles(db, None, lo, today,
                                                                  int(settings_service.get(db, "repetitive_nozzle_threshold"))):
        if (s := by_id.get(sid)) and s.status == "active":
            _raise(found, f"rep_nozzle:{sid}:{a}", "repetitive_nozzle", "low", f"{s.name} on nozzle {nozzle} for {n} days", s,
                   nozzle=nozzle, start=str(a), end=str(b), days=n)
    # 7. missed spot checks (audit attendance) in the last 7 days
    missed: dict = defaultdict(int)
    since = datetime.combine(today - timedelta(days=7), datetime.min.time(), tzinfo=IST)
    for r in db.query(AuditAttendanceRequest).filter(AuditAttendanceRequest.response_status == "timed_out",
                                                     AuditAttendanceRequest.triggered_at >= since).all():
        missed[r.staff_id] += 1
    for sid, n in missed.items():
        if n >= 2 and (s := by_id.get(sid)):
            _raise(found, f"audit_missed:{sid}:{today.isocalendar()[1]}", "audit_missed", "high",
                   f"{s.name} missed {n} spot checks this week", s, missed=n)

    # upsert found, clear the ones that went away (resolved ones stay resolved)
    raised = cleared = 0
    existing = {a.key: a for a in db.query(ComplianceAlert).all()}
    for key, f in found.items():
        a = existing.get(key)
        if a is None:
            db.add(ComplianceAlert(key=key, first_seen=today, last_seen=today, status="open", **f))
            raised += 1
        else:
            a.last_seen, a.title, a.detail, a.severity = today, f["title"], f["detail"], f["severity"]
            if a.status == "cleared":
                a.status = "open"
                raised += 1
    for key, a in existing.items():
        # only conditions this job detects are auto-cleared (e.g. account-deletion requests wait for HR)
        if key not in found and a.status == "open" and a.kind in AUTO_KINDS:
            a.status, a.resolved_by, a.resolved_at = "cleared", "system", datetime.now(timezone.utc)
            cleared += 1
    db.commit()
    open_n = db.query(ComplianceAlert).filter(ComplianceAlert.status == "open").count()
    return {"raised": raised, "cleared": cleared, "open": open_n}


# ---------------------------------------------------------------- demo top-up (SEED_DEMO deployments only)
def job_demo_data(db: Session, today: date) -> dict:
    """Keeps a demo deployment looking alive: realistic punches for the demo company up to yesterday.
    Real punches always win (those days are skipped); never runs when SEED_DEMO is off."""
    from scripts import seed_hr_demo
    shifts = seed_hr_demo.ensure_shifts(db)
    n = seed_hr_demo.backfill_attendance(db, shifts, keep_shifts=True)
    db.commit()
    return {"demo_punches": n}


AUTO_KINDS = {"doc_expired", "doc_expiring", "doc_rejected", "kyc_pending", "no_face", "repeat_absence",
              "repetitive_shift", "repetitive_nozzle", "audit_missed"}


def request_account_deletion(db: Session, staff: Staff, via: str, reason: str | None) -> ComplianceAlert:
    """Employee asked for their account and data to be deleted (Play Store requirement). Raised as a high-severity
    alert for HR, who delete what is not under a legal retention duty and resolve the alert with a note."""
    today = today_ist()
    key = f"deletion:{staff.id}"
    a = db.query(ComplianceAlert).filter(ComplianceAlert.key == key).first()
    title = f"{staff.name} asked to delete their account and data"
    detail = {"via": via, "reason": (reason or "")[:300], "requested_on": str(today)}
    if a is None:
        a = ComplianceAlert(key=key, kind="deletion_request", severity="high", station_id=staff.station_id,
                            staff_id=staff.id, title=title, detail=detail, status="open", first_seen=today, last_seen=today)
        db.add(a)
    else:
        a.status, a.title, a.detail, a.last_seen = "open", title, detail, today
    return a


RUNNERS = {"roster": job_roster, "muster": job_muster, "compliance": job_compliance, "demo_data": job_demo_data}


def jobs() -> tuple[str, ...]:
    from app.config import settings
    # demo punches go in before the compliance checks so a demo company does not show everyone as absent
    return ("demo_data", *JOBS) if settings.seed_demo else JOBS


def run_job(db: Session, name: str, now: datetime | None = None) -> dict:
    today = today_ist(now)
    res = RUNNERS[name](db, today)
    jr = db.get(JobRun, name) or JobRun(name=name)
    jr.last_run_on, jr.last_run_at, jr.detail = today, datetime.now(timezone.utc), res
    db.merge(jr)
    db.commit()
    return res


def tick(db: Session, now: datetime | None = None) -> dict:
    """Run each job once per IST day, after `automation_hour` (default 01:00 IST)."""
    now_ist = (now or datetime.now(timezone.utc)).astimezone(IST)
    if not settings_service.get(db, "automation_enabled") or now_ist.hour < int(settings_service.get(db, "automation_hour")):
        return {}
    out = {}
    for name in jobs():
        jr = db.get(JobRun, name)
        if jr and jr.last_run_on == now_ist.date():
            continue
        try:
            out[name] = run_job(db, name, now)
        except Exception:  # one failing job must not stop the others
            db.rollback()
            logger.exception("automation job %s failed", name)
            out[name] = "failed"
    return out


def status(db: Session) -> list[dict]:
    runs = {j.name: j for j in db.query(JobRun).all()}
    return [{"name": n, "last_run_on": runs[n].last_run_on if n in runs else None,
             "last_run_at": runs[n].last_run_at if n in runs else None, "detail": runs[n].detail if n in runs else {}}
            for n in jobs()]

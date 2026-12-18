"""Mobile self-onboarding (SOW: user app "self-onboarding"). No login needed.

A new employee picks their branch, fills in their details, records their face (liveness checked in the app) and gets a
user-app login straight away. The Staff record starts as `pending_kyc`: they can sign in, upload KYC documents and see
their status, but punches are rejected until HR verifies a document and activates them (KYC page on the dashboard).
"""
import re
import threading
import time
import uuid
from collections import defaultdict, deque
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import biometric, face_engine, settings_service, staff_fields
from app.audit import write_log
from app.db import get_db
from app.models import FaceTemplate, Staff, Station, User
from app.security import create_token, hash_password

router = APIRouter(prefix="/api/onboarding", tags=["self-onboarding"])

# ---------------------------------------------------------------- abuse guard (per client IP, in-process)
_WINDOW_S, _MAX_PER_WINDOW = 3600, 10
_hits: dict[str, deque] = defaultdict(deque)
_lock = threading.Lock()


def _rate_limit(request: Request) -> None:
    ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "?")).split(",")[0].strip()
    now = time.monotonic()
    with _lock:
        q = _hits[ip]
        while q and now - q[0] > _WINDOW_S:
            q.popleft()
        if len(q) >= _MAX_PER_WINDOW:
            raise HTTPException(429, "Too many registration attempts. Please try again later.")
        q.append(now)


def _enabled(db: Session) -> None:
    if not settings_service.get(db, "self_onboarding_enabled"):
        raise HTTPException(403, "Self-registration is turned off. Please contact HR.")


@router.get("/branches")
def branches(db: Session = Depends(get_db)):
    """Branches a new employee can pick (public: id, code and name only)."""
    _enabled(db)
    rows = db.query(Station).filter(Station.status == "active").order_by(Station.name).all()
    return [{"id": str(s.id), "code": s.code, "name": s.name} for s in rows]


class RegisterIn(BaseModel):
    name: str = Field(min_length=2, max_length=128)
    email: str = Field(min_length=5, max_length=254)
    contact_number: str
    password: str = Field(min_length=8, max_length=128)
    station_id: uuid.UUID
    department: str | None = Field(default=None, max_length=64)
    designation: str | None = Field(default=None, max_length=64)
    date_of_birth: date | None = None
    image_base64: str = Field(min_length=100)
    liveness: dict = {}

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(v.split())
        if not re.fullmatch(r"[A-Za-z][A-Za-z .'-]+", v):
            raise ValueError("Enter your full name (letters only)")
        return v

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v):
            raise ValueError("Enter a valid email address")
        return v

    @field_validator("contact_number")
    @classmethod
    def _phone(cls, v: str) -> str:
        digits = re.sub(r"\D", "", v)
        if len(digits) == 12 and digits.startswith("91"):
            digits = digits[2:]
        if not re.fullmatch(r"[6-9]\d{9}", digits):
            raise ValueError("Enter a valid 10-digit mobile number")
        return digits

    @field_validator("password")
    @classmethod
    def _password(cls, v: str) -> str:
        if not (re.search(r"[A-Za-z]", v) and re.search(r"\d", v)):
            raise ValueError("Password needs at least one letter and one number")
        return v

    @field_validator("date_of_birth")
    @classmethod
    def _dob(cls, v: date | None) -> date | None:
        if v and not (date(1940, 1, 1) <= v <= date.today().replace(year=date.today().year - 18)):
            raise ValueError("You must be at least 18 years old")
        return v


def _next_employee_code(db: Session) -> str:
    """Next EMPnnn code (same series as the demo/bulk data)."""
    nums = [int(m.group(1)) for (c,) in db.query(Staff.employee_code).all() if (m := re.fullmatch(r"EMP(\d+)", c or ""))]
    return f"EMP{(max(nums) + 1) if nums else 1:03d}"


def _duplicate_face(db: Session, embedding, dims: int, threshold: float) -> Staff | None:
    """Is this face already enrolled for someone else (any branch, any status)? Stops one person holding two records."""
    probe = biometric.validate_embedding(embedding, dims)
    for t in db.query(FaceTemplate).filter(FaceTemplate.dimensions == dims).all():
        if float(probe @ biometric.decrypt_vector(t.template_encrypted)) >= threshold:
            return db.get(Staff, t.staff_id)
    return None


@router.post("/register", status_code=201)
def register(body: RegisterIn, request: Request, db: Session = Depends(get_db)):
    _enabled(db)
    _rate_limit(request)
    st = db.get(Station, body.station_id)
    if not st or st.status != "active":
        raise HTTPException(404, "Pick a valid branch")
    if db.query(User).filter(User.email == body.email).first():
        raise HTTPException(409, "This email is already registered. Sign in instead, or ask HR to reset your password.")
    if db.query(Staff).filter(Staff.contact_number == body.contact_number, Staff.status != "inactive").first():
        raise HTTPException(409, "This mobile number is already registered. Please contact HR.")
    try:
        emb, info = face_engine.embed(body.image_base64)
    except face_engine.FaceImageError as e:
        raise HTTPException(422, str(e))
    threshold = float(settings_service.get(db, "face_engine_match_threshold"))
    if _duplicate_face(db, emb, face_engine.EMBEDDING_DIMS, threshold):
        write_log(db, f"self:{body.email}", "self_onboard_duplicate_face", "Station", st.id, st.id)
        db.commit()
        raise HTTPException(409, "This face is already registered with another employee record. Please contact HR.")

    extra = {k: v for k, v in {"department": body.department, "designation": body.designation,
                               "date_of_birth": body.date_of_birth.isoformat() if body.date_of_birth else None,
                               "joining_date": date.today().isoformat()}.items() if v}
    try:  # only keep the keys this company has defined as staff fields
        defined = {k: v for k, v in extra.items() if k in {d.key for d in staff_fields.active_defs(db)}}
        custom = staff_fields.clean(db, defined, require_all=False)
    except staff_fields.FieldError as e:
        raise HTTPException(422, str(e))

    for _ in range(5):  # employee codes are unique; retry if two people register at the same moment
        user = User(email=body.email, name=body.name, password_hash=hash_password(body.password), role="staff",
                    scope_station_ids=[str(st.id)])
        s = Staff(employee_code=_next_employee_code(db), station_id=st.id, name=body.name,
                  contact_number=body.contact_number, status="pending_kyc", enrolled_via="mobile_self_onboard",
                  custom_fields=custom)
        db.add_all([user, s])
        try:
            db.flush()
            break
        except IntegrityError:
            db.rollback()
    else:
        raise HTTPException(409, "Could not create your record, please try again")
    s.user_id = user.id
    t = biometric.enroll(db, s, emb, face_engine.EMBEDDING_DIMS)
    db.flush()
    write_log(db, f"self:{body.email}", "staff_self_onboard", "Staff", s.id, st.id,
              detail={"employee_code": s.employee_code, "face_version": t.version, "liveness": body.liveness, **info})
    db.commit()

    from app.rbac import resolve_scope
    from app.deps import Principal
    from app.routers.auth import user_payload
    p = Principal(scope=resolve_scope(db, user), caps=set(user.role_obj.capabilities or []), user=user)
    return {"token": create_token(str(user.id)), "user": user_payload(p), "employee_code": s.employee_code,
            "status": s.status}


class PublicDeletionIn(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    reason: str | None = Field(default=None, max_length=300)


@router.post("/deletion-request")
def public_deletion_request(body: PublicDeletionIn, request: Request, db: Session = Depends(get_db)):
    """Web form for people who no longer have the app (Play Store requirement). Always answers the same way, so it
    cannot be used to find out who has an account."""
    _rate_limit(request)
    email = body.email.strip().lower()
    user = db.query(User).filter(User.email == email).first()
    staff = db.query(Staff).filter(Staff.user_id == user.id).first() if user else None
    if staff:
        from app import automation_service
        automation_service.request_account_deletion(db, staff, "web", body.reason)
        write_log(db, f"self:{email}", "account_deletion_request", "Staff", staff.id, staff.station_id, body.reason)
        db.commit()
    return {"received": True,
            "message": "If an account exists for this email, HR will delete it and its personal data within 30 days "
                       "and confirm by email."}

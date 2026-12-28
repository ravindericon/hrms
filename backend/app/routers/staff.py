import csv
import io
import uuid
from datetime import date

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import biometric, bulk_service, face_engine, settings_service, staff_fields
from app.audit import write_log
from app.db import get_db
from app.deps import Principal, get_staff_in_scope, require, scoped_staff
from app.models import BulkUploadBatch, FaceTemplate, Staff, StaffDocument, Station, Vendor

router = APIRouter(prefix="/api/staff", tags=["staff"])


def _doc(d: StaffDocument) -> dict:
    from app.document_service import doc_dict
    return doc_dict(d)


def _staff(s: Staff, docs: bool = False) -> dict:
    out = {"id": str(s.id), "employee_code": s.employee_code, "name": s.name, "contact_number": s.contact_number,
           "station_id": str(s.station_id), "vendor_id": str(s.vendor_id) if s.vendor_id else None, "status": s.status,
           "enrolled_via": s.enrolled_via, "has_face_template": s.has_face_template, "created_at": s.created_at,
           "custom_fields": s.custom_fields or {},
           "manager_user_id": str(s.manager_user_id) if s.manager_user_id else None,
           "manager_name": s.manager.name if s.manager_user_id and s.manager else None,
           "app_login_email": s.user.email if s.user_id and s.user else None,
           "app_login_role": s.user.role if s.user_id and s.user else None,
           "shift_id": str(s.shift_id) if s.shift_id else None}
    if docs:
        out["documents"] = [_doc(d) for d in s.documents]
    return out


EMAIL_RE = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class StaffIn(BaseModel):
    employee_code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1)
    contact_number: str = Field(pattern=r"^\+?\d{10,15}$")
    station_id: uuid.UUID
    vendor_id: uuid.UUID | None = None
    enrolled_via: str = Field(default="web", pattern="^(web|kiosk|mobile_self_onboard|bulk_upload)$")
    custom_fields: dict = {}
    # optional: create the employee's app login in the same step (both or neither)
    app_email: str | None = Field(default=None, min_length=5, max_length=256, pattern=EMAIL_RE)
    app_password: str | None = Field(default=None, min_length=8, max_length=128)

    @model_validator(mode="after")
    def _login_pair(self):
        if bool(self.app_email) != bool(self.app_password):
            raise ValueError("App login needs both an email and a password")
        return self


class StaffPatch(BaseModel):
    name: str | None = None
    contact_number: str | None = Field(default=None, pattern=r"^\+?\d{10,15}$")
    station_id: uuid.UUID | None = None
    vendor_id: uuid.UUID | None = None
    custom_fields: dict | None = None


class ReasonIn(BaseModel):
    reason: str = Field(min_length=5, max_length=500)


@router.get("")
def list_staff(station_id: uuid.UUID | None = None, status: str | None = None, q: str | None = None,
               limit: int = Query(50, le=500), offset: int = 0, db: Session = Depends(get_db),
               p: Principal = Depends(require("staff.read"))):
    query = scoped_staff(db, p)
    if station_id:
        p.scope.require_station(station_id)
        query = query.filter(Staff.station_id == station_id)
    if status:
        query = query.filter(Staff.status == status)
    if q:
        like = f"%{q}%"
        query = query.filter(or_(Staff.name.ilike(like), Staff.employee_code.ilike(like), Staff.contact_number.ilike(like)))
    total = query.count()
    rows = query.order_by(Staff.name).offset(offset).limit(limit).all()
    return {"total": total, "items": [_staff(s) for s in rows]}


@router.post("", status_code=201)
def create_staff(body: StaffIn, db: Session = Depends(get_db), p: Principal = Depends(require("staff.write"))):
    p.scope.require_station(body.station_id)
    if p.scope.vendor_id:
        raise HTTPException(403, "Vendor users cannot create staff")
    if not db.get(Station, body.station_id):
        raise HTTPException(404, "Invalid station_id")
    if body.vendor_id and not db.get(Vendor, body.vendor_id):
        raise HTTPException(404, "Invalid vendor_id")
    try:
        custom = staff_fields.clean(db, body.custom_fields, require_all=True)
    except staff_fields.FieldError as e:
        raise HTTPException(422, str(e))
    s = Staff(**body.model_dump(exclude={"custom_fields", "app_email", "app_password"}), custom_fields=custom, status="pending_kyc")
    db.add(s)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "employee_code already exists")
    write_log(db, p.actor, "staff_create", "Staff", s.id, s.station_id, body.enrolled_via)
    if body.app_email:  # same transaction: a taken email leaves no half-created employee behind
        _save_app_login(db, p, s, body.app_email, body.app_password)
    db.commit()
    return _staff(s, docs=True)


@router.get("/bulk-template")
def bulk_template(db: Session = Depends(get_db), _: Principal = Depends(require("staff.bulk_upload"))):
    buf = io.StringIO()
    extra = [d.key for d in staff_fields.active_defs(db)]
    csv.writer(buf).writerows([bulk_service.REQUIRED + ["vendor_code"] + extra, ["E1001", "Rahul Kumar", "9999999999", "STN-001", "VND-01"]])
    return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=staff_template.csv"})


@router.post("/bulk-upload")
async def bulk_upload(file: UploadFile = File(...), db: Session = Depends(get_db), p: Principal = Depends(require("staff.bulk_upload"))):
    if p.user is None:
        raise HTTPException(403, "Dashboard login required")
    content = await file.read()
    try:
        rows = bulk_service.parse_file(content, file.filename or "")
    except bulk_service.UnsupportedFormat as e:
        raise HTTPException(415, str(e))
    except Exception:
        raise HTTPException(422, "File could not be parsed")
    b = bulk_service.import_rows(db, p, rows, file.filename or "upload")
    return {"batch_id": str(b.id), "total_rows": b.total_rows, "imported": b.imported, "failed": b.failed, "failures": b.failures}


@router.get("/bulk-batches")
def bulk_batches(db: Session = Depends(get_db), p: Principal = Depends(require("staff.bulk_upload"))):
    q = db.query(BulkUploadBatch).order_by(BulkUploadBatch.created_at.desc()).limit(50)
    return [{"id": str(b.id), "filename": b.filename, "total_rows": b.total_rows, "imported": b.imported, "failed": b.failed,
             "created_at": b.created_at, "failures": b.failures} for b in q.all() if p.scope.is_global or b.uploaded_by == p.user.id]


class BulkManagerIn(BaseModel):
    staff_ids: list[uuid.UUID] = Field(min_length=1, max_length=500)
    manager_user_id: uuid.UUID | None = None


@router.put("/manager-bulk")
def set_manager_bulk(body: BulkManagerIn, db: Session = Depends(get_db), p: Principal = Depends(require("staff.write"))):
    """Assign (or clear) one reporting manager for many employees. Skips the manager's own staff record."""
    from app.models import User
    if body.manager_user_id is not None:
        m = db.get(User, body.manager_user_id)
        if not m or m.status != "active":
            raise HTTPException(422, "Manager must be an active login")
    changed, skipped = 0, 0
    for sid in body.staff_ids:
        s = get_staff_in_scope(db, p, sid)
        if body.manager_user_id is not None and s.user_id == body.manager_user_id:
            skipped += 1
            continue
        if s.manager_user_id != body.manager_user_id:
            write_log(db, p.actor, "staff_manager_set", "Staff", s.id, s.station_id,
                      detail={"from": str(s.manager_user_id) if s.manager_user_id else None,
                              "to": str(body.manager_user_id) if body.manager_user_id else None, "bulk": True})
            s.manager_user_id = body.manager_user_id
            changed += 1
    db.commit()
    return {"changed": changed, "skipped_self": skipped}


@router.get("/{staff_id}/calendar")
def staff_calendar(staff_id: uuid.UUID, month: str = Query(..., pattern=r"^\d{4}-\d{2}$"), db: Session = Depends(get_db),
                   p: Principal = Depends(require("attendance.read"))):
    from app.attendance_rules import month_calendar
    s = get_staff_in_scope(db, p, staff_id)
    y, m = map(int, month.split("-"))
    return {"staff": {"id": str(s.id), "name": s.name, "employee_code": s.employee_code}, **month_calendar(db, s, y, m)}


@router.get("/manager-candidates")
def manager_candidates(db: Session = Depends(get_db), p: Principal = Depends(require("staff.write"))):
    """Active logins that can be a reporting manager (dashboard users and staff app logins)."""
    from app.models import Role, User
    rows = db.query(User, Role).join(Role, Role.name == User.role).filter(User.status == "active").order_by(User.name).all()
    return [{"id": str(u.id), "name": u.name, "email": u.email, "role": u.role, "role_label": r.label} for u, r in rows]


@router.get("/{staff_id}")
def get_staff(staff_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require("staff.read"))):
    return _staff(get_staff_in_scope(db, p, staff_id), docs=True)


@router.patch("/{staff_id}")
def patch_staff(staff_id: uuid.UUID, body: StaffPatch, db: Session = Depends(get_db), p: Principal = Depends(require("staff.write"))):
    s = get_staff_in_scope(db, p, staff_id)
    changes = body.model_dump(exclude_unset=True)
    if "custom_fields" in changes:
        try:
            s.custom_fields = staff_fields.clean(db, changes.pop("custom_fields"), existing=s.custom_fields, require_all=False)
        except staff_fields.FieldError as e:
            raise HTTPException(422, str(e))
    if "station_id" in changes and changes["station_id"]:
        p.scope.require_station(changes["station_id"])
        if not db.get(Station, changes["station_id"]):
            raise HTTPException(404, "Invalid station_id")
        t = db.get(FaceTemplate, s.id)
        if t:
            t.station_id = changes["station_id"]
    for k, v in changes.items():
        if v is not None or k == "vendor_id":
            setattr(s, k, v)
    write_log(db, p.actor, "staff_update", "Staff", s.id, s.station_id, detail={k: str(v) for k, v in changes.items()})
    db.commit()
    return _staff(s, docs=True)


def _set_status(db: Session, p: Principal, s: Staff, new: str, action: str, reason: str, allowed_from: set[str]):
    if s.status not in allowed_from:
        raise HTTPException(409, f"Cannot {action} a staff member who is '{s.status}'")
    old, s.status = s.status, new
    write_log(db, p.actor, action, "Staff", s.id, s.station_id, reason, {"from": old, "to": new})
    db.commit()
    return _staff(s)


@router.post("/{staff_id}/blacklist")
def blacklist(staff_id: uuid.UUID, body: ReasonIn, db: Session = Depends(get_db), p: Principal = Depends(require("staff.blacklist"))):
    return _set_status(db, p, get_staff_in_scope(db, p, staff_id), "blacklisted", "staff_blacklist", body.reason,
                       {"active", "pending_kyc", "inactive"})


@router.post("/{staff_id}/whitelist")
def whitelist(staff_id: uuid.UUID, body: ReasonIn, db: Session = Depends(get_db), p: Principal = Depends(require("staff.blacklist"))):
    s = get_staff_in_scope(db, p, staff_id)
    target = "active" if s.has_face_template and any(d.status == "verified" for d in s.documents) else "pending_kyc"
    return _set_status(db, p, s, target, "staff_whitelist", body.reason, {"blacklisted"})


@router.post("/{staff_id}/deactivate")
def deactivate(staff_id: uuid.UUID, body: ReasonIn, db: Session = Depends(get_db), p: Principal = Depends(require("staff.write"))):
    return _set_status(db, p, get_staff_in_scope(db, p, staff_id), "inactive", "staff_deactivate", body.reason, {"active", "pending_kyc"})


@router.post("/{staff_id}/activate")
def activate(staff_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require("kyc.verify"))):
    s = get_staff_in_scope(db, p, staff_id)
    if not s.has_face_template:
        raise HTTPException(409, "Enroll a face template first")
    if not any(d.status == "verified" for d in s.documents):
        raise HTTPException(409, "At least one verified KYC document is required")
    return _set_status(db, p, s, "active", "staff_activate", "KYC complete", {"pending_kyc", "inactive"})


# ---------------------------------------------------------------- KYC documents
class DocIn(BaseModel):
    doc_type: str = Field(min_length=2, max_length=48)
    file_ref: str | None = None
    expiry_date: date | None = None


class VerifyIn(BaseModel):
    status: str = Field(pattern="^(verified|rejected)$")
    reason: str | None = None


@router.post("/{staff_id}/documents", status_code=201)
def add_document(staff_id: uuid.UUID, body: DocIn, db: Session = Depends(get_db), p: Principal = Depends(require("staff.write"))):
    s = get_staff_in_scope(db, p, staff_id)
    d = StaffDocument(staff_id=s.id, **body.model_dump())
    db.add(d)
    db.flush()
    write_log(db, p.actor, "kyc_document_add", "StaffDocument", d.id, s.station_id, body.doc_type)
    db.commit()
    return _doc(d)


@router.post("/{staff_id}/documents/upload", status_code=201)
async def upload_document(staff_id: uuid.UUID, doc_type: str = Form(...), doc_number: str | None = Form(None),
                          details: str | None = Form(None), file: UploadFile | None = File(None),
                          db: Session = Depends(get_db), p: Principal = Depends(require("staff.write"))):
    """HR uploads a document for an employee (same rules as the employee app)."""
    from app import document_service as ds
    s = get_staff_in_scope(db, p, staff_id)
    d = await ds.create(db, s, p.actor, "dashboard", doc_type, doc_number, details, file)
    db.commit()
    return _doc(d)


@router.delete("/documents/{doc_id}")
def delete_document(doc_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require("staff.write"))):
    from app import document_service as ds
    d = db.get(StaffDocument, doc_id)
    if not d:
        raise HTTPException(404, "Document not found")
    get_staff_in_scope(db, p, d.staff_id)
    ds.delete(db, p.actor, d, allow_verified=True)
    db.commit()
    return {"deleted": True}


@router.post("/documents/{doc_id}/verify")
def verify_document(doc_id: uuid.UUID, body: VerifyIn, db: Session = Depends(get_db), p: Principal = Depends(require("kyc.verify"))):
    from datetime import datetime, timezone
    d = db.get(StaffDocument, doc_id)
    if not d:
        raise HTTPException(404, "Document not found")
    s = get_staff_in_scope(db, p, d.staff_id)
    if body.status == "rejected" and not body.reason:
        raise HTTPException(422, "A reason is required to reject a document")
    d.status = body.status
    d.reject_reason = body.reason if body.status == "rejected" else None
    d.verified_by = p.user.id if p.user else None
    d.verified_at = datetime.now(timezone.utc)
    write_log(db, p.actor, f"kyc_document_{body.status}", "StaffDocument", d.id, s.station_id, body.reason)
    db.commit()
    return _doc(d)


# ---------------------------------------------------------------- face templates (verification factor only)
class EnrollIn(BaseModel):
    embedding: list[float]


@router.put("/{staff_id}/face")
def enroll_face(staff_id: uuid.UUID, body: EnrollIn, db: Session = Depends(get_db), p: Principal = Depends(require("face.enroll"))):
    s = get_staff_in_scope(db, p, staff_id)
    if s.status == "blacklisted":
        raise HTTPException(409, "Cannot enroll a blacklisted staff member")
    dims = int(settings_service.get(db, "face_embedding_dims", db.get(Station, s.station_id)))
    try:
        t = biometric.enroll(db, s, body.embedding, dims)
    except ValueError as e:
        raise HTTPException(422, str(e))
    write_log(db, p.actor, "face_template_enroll", "FaceTemplate", s.id, s.station_id, detail={"version": t.version})
    db.commit()
    return {"staff_id": str(s.id), "enrolled": True, "version": t.version}


class FacePhotoIn(BaseModel):
    image_base64: str = Field(min_length=100, max_length=15_000_000)


@router.put("/{staff_id}/face-photo")
def enroll_face_photo(staff_id: uuid.UUID, body: FacePhotoIn, db: Session = Depends(get_db),
                      p: Principal = Depends(require("face.enroll"))):
    """Register (or replace) the face from a photo, with the same engine that checks the employee's app punches.
    Only the encrypted template is stored, not the photo."""
    s = get_staff_in_scope(db, p, staff_id)
    if s.status == "blacklisted":
        raise HTTPException(409, "Cannot enroll a blacklisted staff member")
    try:
        emb, info = face_engine.embed(body.image_base64)
    except face_engine.FaceImageError as e:
        raise HTTPException(422, str(e))
    same = biometric.find_duplicate(db, emb, face_engine.EMBEDDING_DIMS,
                                    float(settings_service.get(db, "face_engine_match_threshold")), exclude=s.id)
    if same:
        raise HTTPException(409, "This face is already registered with another employee record")
    t = biometric.enroll(db, s, emb, face_engine.EMBEDDING_DIMS)
    db.flush()
    write_log(db, p.actor, "face_template_enroll", "FaceTemplate", s.id, s.station_id,
              detail={"version": t.version, "via": "dashboard_photo", **info})
    db.commit()
    return {"staff_id": str(s.id), "enrolled": True, "version": t.version}


@router.delete("/{staff_id}/face")
def delete_face(staff_id: uuid.UUID, body: ReasonIn, db: Session = Depends(get_db), p: Principal = Depends(require("face.delete"))):
    s = get_staff_in_scope(db, p, staff_id)
    if not biometric.delete_template(db, s):
        raise HTTPException(404, "No face template on file")
    write_log(db, p.actor, "face_template_delete", "FaceTemplate", s.id, s.station_id, body.reason)
    db.commit()
    return {"staff_id": str(s.id), "deleted": True}


# ---------------------------------------------------------------- user-app login (self-service)
class AppLoginIn(BaseModel):
    email: str = Field(min_length=5, max_length=256, pattern=EMAIL_RE)
    password: str = Field(min_length=8, max_length=128)


def _save_app_login(db: Session, p: Principal, s: Staff, email: str, password: str):
    """Create the staff member's app login, or change its email/password. The caller commits."""
    from app.models import User
    from app.security import hash_password
    if p.user is None:
        raise HTTPException(403, "Dashboard login required")
    email = email.strip().lower()
    clash = db.query(User).filter(User.email == email).first()
    user = db.get(User, s.user_id) if s.user_id else None
    if clash and (user is None or clash.id != user.id):
        raise HTTPException(409, "Email already used by another login")
    if user is None:
        user = User(email=email, name=s.name, password_hash=hash_password(password), role="staff",
                    scope_station_ids=[str(s.station_id)])
        db.add(user)
        db.flush()
        s.user_id = user.id
        action = "staff_app_login_create"
    else:
        if user.role != "staff":
            raise HTTPException(409, "Linked login is not a staff login")
        user.email, user.password_hash, user.status = email, hash_password(password), "active"
        user.scope_station_ids = [str(s.station_id)]
        action = "staff_app_login_reset"
    write_log(db, p.actor, action, "Staff", s.id, s.station_id, detail={"email": email})
    return user


@router.post("/{staff_id}/app-login")
def set_app_login(staff_id: uuid.UUID, body: AppLoginIn, db: Session = Depends(get_db), p: Principal = Depends(require("staff.write"))):
    """Create (or reset the password of) the staff member's user-app login. The login gets the `staff` role and can
    only see/act on its own Staff record via /api/me."""
    s = get_staff_in_scope(db, p, staff_id)
    user = _save_app_login(db, p, s, body.email, body.password)
    db.commit()
    return {"staff_id": str(s.id), "user_id": str(user.id), "email": user.email}


# ---------------------------------------------------------------- reporting manager
class ManagerIn(BaseModel):
    manager_user_id: uuid.UUID | None = None


@router.put("/{staff_id}/manager")
def set_manager(staff_id: uuid.UUID, body: ManagerIn, db: Session = Depends(get_db), p: Principal = Depends(require("staff.write"))):
    """Assign (or clear) the reporting manager. Pending leave keeps its approver; new requests go to the new manager."""
    from app.models import User
    s = get_staff_in_scope(db, p, staff_id)
    if body.manager_user_id is not None:
        m = db.get(User, body.manager_user_id)
        if not m or m.status != "active":
            raise HTTPException(422, "Manager must be an active login")
        if s.user_id == m.id:
            raise HTTPException(422, "A staff member cannot be their own manager")
    old = s.manager_user_id
    s.manager_user_id = body.manager_user_id
    write_log(db, p.actor, "staff_manager_set", "Staff", s.id, s.station_id,
              detail={"from": str(old) if old else None, "to": str(body.manager_user_id) if body.manager_user_id else None})
    db.commit()
    db.refresh(s)
    return _staff(s)

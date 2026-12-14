"""Employee documents: identity numbers (PAN, Aadhaar, UAN) and education certificates (10th, 12th, any number of
degrees), with an optional/required file (PDF or image, max 5 MB) stored on disk under UPLOAD_DIR.
Uploaded by the employee (app) or by HR on their behalf (dashboard); HR verifies or rejects.
Aadhaar numbers are only ever returned masked (XXXX XXXX 1234)."""
import json
import os
import re
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.audit import write_log
from app.config import settings
from app.models import Staff, StaffDocument

MAX_BYTES = 5 * 1024 * 1024
ALLOWED = {"application/pdf": ".pdf", "image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}

# code -> label, number regex (None = no number), number label, file required, multiple allowed, detail fields
DOC_TYPES: dict[str, dict] = {
    "pan": {"label": "PAN card", "number": r"^[A-Z]{5}[0-9]{4}[A-Z]$", "number_label": "PAN number (ABCDE1234F)",
            "file": True, "multiple": False, "fields": []},
    "aadhaar": {"label": "Aadhaar card", "number": r"^[2-9][0-9]{11}$", "number_label": "Aadhaar number (12 digits)",
                "file": True, "multiple": False, "fields": []},
    "uan": {"label": "UAN (PF number)", "number": r"^[0-9]{12}$", "number_label": "UAN (12 digits)",
            "file": False, "multiple": False, "fields": []},
    "class10": {"label": "10th marksheet", "number": None, "file": True, "multiple": False,
                "fields": ["board", "year", "percentage"]},
    "class12": {"label": "12th marksheet", "number": None, "file": True, "multiple": False,
                "fields": ["board", "stream", "year", "percentage"]},
    "degree": {"label": "Degree / diploma", "number": None, "file": True, "multiple": True,
               "fields": ["degree", "specialization", "institution", "year", "percentage"]},
    "passport": {"label": "Passport", "number": r"^[A-Z][0-9]{7}$", "number_label": "Passport number",
                 "file": True, "multiple": False, "fields": []},
    "other": {"label": "Other document", "number": None, "file": True, "multiple": True, "fields": ["title"]},
}
FIELD_LABELS = {"board": "Board", "year": "Passing year", "percentage": "Percentage / CGPA", "stream": "Stream",
                "degree": "Degree (e.g. B.Tech)", "specialization": "Specialization", "institution": "College / university",
                "title": "Document name"}


def types_catalogue() -> list[dict]:
    return [{"code": k, "label": v["label"], "has_number": bool(v["number"]), "number_label": v.get("number_label"),
             "file_required": v["file"], "multiple": v["multiple"],
             "fields": [{"key": f, "label": FIELD_LABELS[f]} for f in v["fields"]]} for k, v in DOC_TYPES.items()]


def mask(doc_type: str, number: str | None) -> str | None:
    if not number:
        return None
    if doc_type == "aadhaar":
        return f"XXXX XXXX {number[-4:]}"
    return number


def doc_dict(d: StaffDocument) -> dict:
    t = DOC_TYPES.get(d.doc_type, {})
    return {"id": str(d.id), "doc_type": d.doc_type, "label": t.get("label", d.doc_type.replace("_", " ").title()),
            "doc_number": mask(d.doc_type, d.doc_number), "details": d.details or {}, "status": d.status,
            "reject_reason": d.reject_reason, "has_file": bool(d.file_path), "file_name": d.file_name,
            "content_type": d.content_type, "file_size": d.file_size, "uploaded_via": d.uploaded_via,
            "file_ref": d.file_ref, "expiry_date": d.expiry_date, "verified_at": d.verified_at, "created_at": d.created_at}


def upload_root() -> Path:
    p = Path(settings.upload_dir).resolve()
    p.mkdir(parents=True, exist_ok=True)
    return p


async def create(db: Session, staff: Staff, actor: str, via: str, doc_type: str, doc_number: str | None,
                 details_json: str | None, file: UploadFile | None) -> StaffDocument:
    t = DOC_TYPES.get(doc_type)
    if not t:
        raise HTTPException(422, "Unknown document type")
    number = re.sub(r"[\s-]", "", (doc_number or "")).upper() or None
    if t["number"]:
        if not number or not re.match(t["number"], number):
            raise HTTPException(422, f"Enter a valid {t.get('number_label') or 'number'}")
    else:
        number = None
    try:
        details = json.loads(details_json) if details_json else {}
    except json.JSONDecodeError:
        raise HTTPException(422, "details must be JSON")
    details = {k: str(v).strip()[:128] for k, v in (details or {}).items() if k in t["fields"] and str(v).strip()}
    if doc_type == "degree" and not details.get("degree"):
        raise HTTPException(422, "Enter the degree name")
    if not t["multiple"]:
        existing = (db.query(StaffDocument).filter(StaffDocument.staff_id == staff.id, StaffDocument.doc_type == doc_type,
                                                   StaffDocument.status.in_(("pending", "verified"))).first())
        if existing:
            raise HTTPException(409, f"{t['label']} is already {existing.status}. Delete it first to replace it.")
    if t["file"] and file is None:
        raise HTTPException(422, f"Attach the {t['label']} (PDF or photo)")

    d = StaffDocument(staff_id=staff.id, doc_type=doc_type, doc_number=number, details=details, status="pending",
                      uploaded_by=actor, uploaded_via=via)
    if file is not None:
        ctype = (file.content_type or "").lower()
        if ctype not in ALLOWED:
            raise HTTPException(422, "Upload a PDF, JPG, PNG or WEBP file")
        data = await file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise HTTPException(422, "File is larger than 5 MB")
        if not data:
            raise HTTPException(422, "The file is empty")
        magic = {".pdf": (b"%PDF",), ".jpg": (b"\xff\xd8\xff",), ".png": (b"\x89PNG",), ".webp": (b"RIFF",)}[ALLOWED[ctype]]
        if not data.startswith(magic):
            raise HTTPException(422, "The file content does not match its type")
        rel = Path("documents") / str(staff.id) / f"{uuid.uuid4().hex}{ALLOWED[ctype]}"
        dest = upload_root() / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        d.file_path, d.file_name, d.content_type, d.file_size = str(rel), (file.filename or rel.name)[:256], ctype, len(data)
    db.add(d)
    db.flush()
    write_log(db, actor, "document_upload", "StaffDocument", d.id, staff.station_id, doc_type,
              {"staff_id": str(staff.id), "via": via, "file": bool(d.file_path)})
    return d


def delete(db: Session, actor: str, d: StaffDocument, allow_verified: bool = False) -> None:
    if d.status == "verified" and not allow_verified:
        raise HTTPException(409, "A verified document can only be removed by HR")
    if d.file_path:
        try:
            os.remove(upload_root() / d.file_path)
        except OSError:
            pass
    write_log(db, actor, "document_delete", "StaffDocument", d.id, None, d.doc_type, {"staff_id": str(d.staff_id)})
    db.delete(d)


def file_path(d: StaffDocument) -> Path:
    if not d.file_path:
        raise HTTPException(404, "No file attached")
    p = (upload_root() / d.file_path).resolve()
    if upload_root() not in p.parents or not p.exists():
        raise HTTPException(404, "File missing")
    return p

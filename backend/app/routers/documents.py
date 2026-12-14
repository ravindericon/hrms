"""Document catalogue + file download (owner or HR with access to the employee)."""
import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app import document_service as ds
from app.db import get_db
from app.deps import Principal, get_principal, scoped_staff
from app.models import Staff, StaffDocument

router = APIRouter(prefix="/api", tags=["documents"])


@router.get("/document-types")
def document_types(_: Principal = Depends(get_principal)):
    return ds.types_catalogue()


@router.get("/documents/{doc_id}/file")
def download(doc_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(get_principal)):
    d = db.get(StaffDocument, doc_id)
    staff = db.get(Staff, d.staff_id) if d else None
    if not d or not staff:
        raise HTTPException(404, "Document not found")
    own = p.user is not None and staff.user_id == p.user.id
    if not own and not (p.can("staff.read") and scoped_staff(db, p).filter(Staff.id == staff.id).first()):
        raise HTTPException(404, "Document not found")
    return FileResponse(ds.file_path(d), media_type=d.content_type or "application/octet-stream",
                        filename=d.file_name or f"{d.doc_type}{ds.ALLOWED.get(d.content_type, '')}")

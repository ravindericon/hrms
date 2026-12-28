"""Face template store + matching.

Templates are embedding vectors produced by the (Phase 2) on-device model. They are encrypted with
Fernet (MultiFernet => key rotation) and kept in the separate `biometric` schema. Plain vectors only
exist in memory during a match. Matching is a verification step against a KYC-enrolled staff record:
a face never creates an identity (Core Rule #3).
"""
import base64
import hashlib
import json
import logging
import uuid

import numpy as np
from cryptography.fernet import Fernet, MultiFernet
from sqlalchemy.orm import Session

from app.config import settings
from app.models import FaceTemplate, Staff

logger = logging.getLogger("hrms.biometric")
_fernet: MultiFernet | None = None


def _get_fernet() -> MultiFernet:
    global _fernet
    if _fernet is None:
        keys = [k.strip() for k in settings.biometric_keys.split(",") if k.strip()]
        if not keys:
            # Dev convenience only: key derived from the JWT secret. Production MUST set BIOMETRIC_KEYS.
            keys = [base64.urlsafe_b64encode(hashlib.sha256(("bio:" + settings.jwt_secret).encode()).digest()).decode()]
            logger.warning("BIOMETRIC_KEYS not set - using derived development key")
        _fernet = MultiFernet([Fernet(k) for k in keys])
    return _fernet


def reset_keys_cache() -> None:
    global _fernet
    _fernet = None


def validate_embedding(vec, dims: int) -> np.ndarray:
    try:
        arr = np.asarray(vec, dtype=np.float64)
    except (TypeError, ValueError):
        raise ValueError("embedding must be a flat list of numbers")
    if arr.ndim != 1 or arr.shape[0] != dims:
        raise ValueError(f"embedding must be a flat list of {dims} floats")
    if not np.all(np.isfinite(arr)) or np.linalg.norm(arr) == 0:
        raise ValueError("embedding is not valid")
    return arr / np.linalg.norm(arr)


def encrypt_vector(vec: np.ndarray) -> bytes:
    return _get_fernet().encrypt(json.dumps(vec.tolist()).encode())


def decrypt_vector(blob: bytes) -> np.ndarray:
    return np.asarray(json.loads(_get_fernet().decrypt(bytes(blob))), dtype=np.float64)


def enroll(db: Session, staff: Staff, embedding, dims: int) -> FaceTemplate:
    vec = validate_embedding(embedding, dims)
    row = db.get(FaceTemplate, staff.id)
    blob = encrypt_vector(vec)
    if row:
        row.template_encrypted, row.dimensions, row.station_id = blob, dims, staff.station_id
        row.version += 1
    else:
        row = FaceTemplate(staff_id=staff.id, station_id=staff.station_id, template_encrypted=blob, dimensions=dims)
        db.add(row)
    staff.has_face_template = True
    return row


def delete_template(db: Session, staff: Staff) -> bool:
    row = db.get(FaceTemplate, staff.id)
    if not row:
        return False
    db.delete(row)
    staff.has_face_template = False
    return True


def verify(db: Session, staff_id: uuid.UUID, embedding, dims: int) -> float | None:
    """1:1 verification. Returns cosine similarity, or None if the staff member has no template."""
    row = db.get(FaceTemplate, staff_id)
    if not row:
        return None
    if row.dimensions != dims:
        raise ValueError("Face template was enrolled with a different face model - re-enrol the face")
    probe = validate_embedding(embedding, dims)
    return float(np.dot(probe, decrypt_vector(row.template_encrypted)))


def identify(db: Session, station_id: uuid.UUID, embedding, dims: int, threshold: float):
    """1:N against the station's ACTIVE roster. Returns (staff_id or None, best_score)."""
    probe = validate_embedding(embedding, dims)
    rows = (db.query(FaceTemplate).join(Staff, Staff.id == FaceTemplate.staff_id)
            .filter(FaceTemplate.station_id == station_id, Staff.status == "active", FaceTemplate.dimensions == dims).all())
    best_id, best = None, -1.0
    for r in rows:
        s = float(np.dot(probe, decrypt_vector(r.template_encrypted)))
        if s > best:
            best_id, best = r.staff_id, s
    return (best_id if best >= threshold else None), (best if best_id else 0.0)


def find_duplicate(db: Session, embedding, dims: int, threshold: float, exclude=None) -> Staff | None:
    """Is this face already enrolled for someone else (any branch, any status)? Stops one person holding two records."""
    probe = validate_embedding(embedding, dims)
    for t in db.query(FaceTemplate).filter(FaceTemplate.dimensions == dims).all():
        if t.staff_id != exclude and float(probe @ decrypt_vector(t.template_encrypted)) >= threshold:
            return db.get(Staff, t.staff_id)
    return None

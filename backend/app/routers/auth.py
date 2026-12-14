from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.audit import write_log
from app.db import get_db
from app.deps import Principal, get_principal
from app.models import User
from app.security import create_token, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    email: str
    password: str


def user_payload(p: Principal) -> dict:
    u = p.user
    return {"id": str(u.id), "name": u.name, "email": u.email, "role": u.role, "role_label": u.role_obj.label,
            "scope_level": u.role_obj.scope_level, "capabilities": sorted(p.caps),
            "scope": {"global": p.scope.is_global, "station_ids": [str(s) for s in p.scope.station_ids],
                      "vendor_id": str(p.scope.vendor_id) if p.scope.vendor_id else None}}


@router.post("/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == body.email.strip().lower()).first()
    if not user or user.status != "active" or not verify_password(body.password, user.password_hash):
        write_log(db, "anonymous", "login_failed", "User", body.email[:64])
        db.commit()
        raise HTTPException(401, "Invalid credentials")
    from app.rbac import resolve_scope
    p = Principal(scope=resolve_scope(db, user), caps=set(user.role_obj.capabilities or []), user=user)
    return {"token": create_token(str(user.id)), "user": user_payload(p)}


@router.get("/me")
def me(p: Principal = Depends(get_principal)):
    if not p.user:
        raise HTTPException(403, "Dashboard login required")
    return user_payload(p)

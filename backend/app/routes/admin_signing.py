from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from ..db import get_db
from ..deps import admin_deps, require_admin
from .. import models as m
from ..services import audit, signing_health

router = APIRouter(prefix="/api/admin/signing", dependencies=admin_deps)


class ExpiryIn(BaseModel):
    certificate_expires_at: str | None = None
    profile_expires_at: str | None = None
    push_certificate_expires_at: str | None = None


@router.get("/status")
def status(db: Session = Depends(get_db)):
    return signing_health.status(db)


@router.put("/expiry")
def set_expiry(body: ExpiryIn, admin: m.User = Depends(require_admin), db: Session = Depends(get_db)):
    fields = body.model_dump(exclude_unset=True)
    try:
        signing_health.set_manual(db, fields)
    except ValueError as e:
        raise HTTPException(400, f"invalid date: {e}") from e
    audit.record(db, admin, "signing.expiry", None,
                 ", ".join(f"{k}={v}" for k, v in sorted(fields.items())) or "no change")
    return signing_health.status(db)

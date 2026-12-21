from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from ..config import settings
from ..db import get_db
from ..deps import admin_deps, require_admin
from .. import models as m
from ..services import asc, audit, jobs

router = APIRouter(prefix="/api/admin/apple", dependencies=admin_deps)


def _enabled():
    if not settings.asc_enabled:
        raise HTTPException(409, "App Store Connect automation is disabled")


@router.get("/status")
def status(db: Session = Depends(get_db)):
    return asc.status(db)


@router.post("/sync")
def sync(admin: m.User = Depends(require_admin), db: Session = Depends(get_db)):
    _enabled()
    job = jobs.enqueue(db, "apple_sync")
    audit.record(db, admin, "apple.sync", str(job.id))
    return JSONResponse({"job_id": job.id}, status_code=202)


@router.post("/certificate")
def certificate(admin: m.User = Depends(require_admin), db: Session = Depends(get_db)):
    _enabled()
    if not settings.p12_password:
        raise HTTPException(409, "P12_PASSWORD must be set to protect the generated .p12")
    job = jobs.enqueue(db, "apple_certificate")
    audit.record(db, admin, "apple.certificate", str(job.id))
    return JSONResponse({"job_id": job.id}, status_code=202)

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..db import get_db
from ..deps import admin_deps, require_admin
from .. import models as m, schemas
from ..services import audit, jobs

router = APIRouter(prefix="/api/admin", dependencies=admin_deps)


@router.post("/resign-all")
def resign_all(admin: m.User = Depends(require_admin), db: Session = Depends(get_db)):
    job = jobs.create_job(db, "resign_all")
    audit.record(db, admin, "resign_all", str(job.id))
    jobs.start(job.id)
    return JSONResponse({"job_id": job.id}, status_code=202)


@router.get("/jobs")
def list_jobs(limit: int = 20, db: Session = Depends(get_db)):
    limit = max(1, min(limit, 200))
    rows = db.scalars(select(m.SignJob).order_by(m.SignJob.id.desc()).limit(limit)).all()
    return [schemas.job_out(j) for j in rows]


@router.get("/jobs/{job_id}")
def get_job(job_id: int, db: Session = Depends(get_db)):
    j = db.get(m.SignJob, job_id)
    if j is None:
        raise HTTPException(404, "job not found")
    return schemas.job_out(j)

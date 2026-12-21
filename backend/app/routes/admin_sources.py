import hashlib
import os
import secrets
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import JSONResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload
from ..config import settings
from ..db import get_db
from ..deps import admin_deps, require_admin
from .. import models as m, schemas
from ..services import audit, jobs, source_sync, ipa_info

router = APIRouter(prefix="/api/admin", dependencies=admin_deps)

VERSION_STATUSES = {"new", "downloading", "signing", "signed", "published", "superseded", "failed"}


@router.get("/sources")
def list_sources(db: Session = Depends(get_db)):
    return [schemas.source_out(s) for s in db.scalars(select(m.Source).order_by(m.Source.id))]


@router.post("/sources", status_code=201)
def add_source(body: schemas.SourceIn, admin: m.User = Depends(require_admin), db: Session = Depends(get_db)):
    try:
        source_sync.check_url(body.url)
    except source_sync.HostNotAllowed as e:
        raise HTTPException(400, str(e))
    if db.scalar(select(m.Source).where(m.Source.url == body.url)):
        raise HTTPException(409, "source already exists")
    s = m.Source(name=body.name.strip()[:255] or body.url, url=body.url)
    db.add(s)
    db.commit()
    audit.record(db, admin, "source.add", str(s.id), s.url)
    return schemas.source_out(s)


@router.delete("/sources/{source_id}", status_code=204)
def delete_source(source_id: int, admin: m.User = Depends(require_admin), db: Session = Depends(get_db)):
    s = db.get(m.Source, source_id)
    if s is None:
        raise HTTPException(404, "source not found")
    db.delete(s)
    db.commit()
    audit.record(db, admin, "source.delete", str(source_id))
    return Response(status_code=204)


@router.post("/sources/{source_id}/sync")
def sync(source_id: int, db: Session = Depends(get_db)):
    s = db.get(m.Source, source_id)
    if s is None:
        raise HTTPException(404, "source not found")
    try:
        return source_sync.sync_source(db, s)
    except source_sync.HostNotAllowed as e:
        raise HTTPException(400, str(e))
    except source_sync.SyncError as e:
        raise HTTPException(502, str(e))


@router.get("/versions")
def list_versions(status: str | None = None, db: Session = Depends(get_db)):
    q = select(m.AppVersion).options(joinedload(m.AppVersion.app)).order_by(m.AppVersion.id.desc())
    if status:
        if status not in VERSION_STATUSES:
            raise HTTPException(400, "unknown status")
        q = q.where(m.AppVersion.status == status)
    return [schemas.version_out(v, with_app_name=True) for v in db.scalars(q)]


@router.post("/versions/{version_id}/sign")
def sign(version_id: int, admin: m.User = Depends(require_admin), db: Session = Depends(get_db)):
    v = db.get(m.AppVersion, version_id)
    if v is None:
        raise HTTPException(404, "version not found")
    if v.status in ("downloading", "signing", "superseded"):
        raise HTTPException(409, f"version is {v.status}")
    job = jobs.create_job(db, "sign", v.id)
    audit.record(db, admin, "version.sign", str(v.id))
    jobs.start(job.id)
    return JSONResponse({"job_id": job.id}, status_code=202)


@router.post("/versions/{version_id}/publish")
def publish(version_id: int, admin: m.User = Depends(require_admin), db: Session = Depends(get_db)):
    v = db.get(m.AppVersion, version_id)
    if v is None:
        raise HTTPException(404, "version not found")
    if v.status != "signed":
        raise HTTPException(409, "only signed versions can be published")
    for old in db.scalars(select(m.AppVersion).where(m.AppVersion.app_id == v.app_id,
                                                      m.AppVersion.status == "published")):
        old.status = "superseded"
    v.status = "published"
    db.commit()
    audit.record(db, admin, "version.publish", str(v.id))
    return schemas.version_out(v)


@router.post("/apps/upload", status_code=201)
def upload(file: UploadFile = File(...), admin: m.User = Depends(require_admin), db: Session = Depends(get_db)):
    raw_dir = os.path.join(settings.storage_dir, "raw")
    os.makedirs(raw_dir, exist_ok=True)
    tmp = os.path.join(raw_dir, f"upload-{secrets.token_hex(6)}.part")
    h, size = hashlib.sha256(), 0
    try:
        with open(tmp, "wb") as out:
            while chunk := file.file.read(1024 * 1024):
                size += len(chunk)
                if size > settings.max_download_bytes:
                    raise HTTPException(413, "file too large")
                h.update(chunk)
                out.write(chunk)
        try:
            info = ipa_info.read_info(tmp)  # in-memory plist read, nothing extracted
        except ipa_info.BadIpa as e:
            raise HTTPException(400, str(e))
        sha = h.hexdigest()
        final = os.path.join(raw_dir, f"{sha}.ipa")
        if os.path.exists(final):
            os.unlink(tmp)
        else:
            os.replace(tmp, final)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    app = db.scalar(select(m.App).where(m.App.bundle_id == info["bundle_id"]))
    if app is None:
        app = m.App(bundle_id=info["bundle_id"], name=info["name"])
        db.add(app)
        db.flush()
    elif not app.name:
        app.name = info["name"]
    if db.scalar(select(m.AppVersion.id).where(m.AppVersion.app_id == app.id,
                                               m.AppVersion.version == info["version"],
                                               m.AppVersion.build_version == info["build_version"])):
        db.rollback()
        raise HTTPException(409, "this version already exists")
    v = m.AppVersion(app_id=app.id, version=info["version"], build_version=info["build_version"],
                     status="new", size=size, sha256=sha)
    db.add(v)
    db.commit()
    audit.record(db, admin, "app.upload", str(v.id), info["bundle_id"])
    return schemas.version_out(v)

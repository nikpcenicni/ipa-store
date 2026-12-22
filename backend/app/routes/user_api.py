from datetime import datetime, timezone
from urllib.parse import quote
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..config import settings
from ..db import get_db
from ..deps import api_deps, require_user
from .. import models as m, schemas
from ..services import app_tokens, audit, icons, install_tokens, installs, mdm

router = APIRouter(prefix="/api", dependencies=api_deps)


def published_version(db, app_id: int):
    return db.scalar(select(m.AppVersion).where(m.AppVersion.app_id == app_id,
                                                m.AppVersion.status == "published")
                     .order_by(m.AppVersion.id.desc()))


@router.get("/devices/mine")
def my_devices(user: m.User = Depends(require_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(m.Device).where(m.Device.user_id == user.id).order_by(m.Device.id)).all()
    return [schemas.device_out(d) | {"app_sync": _app_sync(db, d)} for d in rows]


def _app_sync(db, d: m.Device) -> dict | None:
    e = mdm.for_device(db, d.id)
    return {"last_sync_at": schemas.iso(e.last_sync_at)} if e else None


@router.get("/app-sign-ins")
def my_app_sign_ins(request: Request, user: m.User = Depends(require_user), db: Session = Depends(get_db)):
    return app_tokens.listed(db, user.id, getattr(request.state, "app_token", None))


@router.delete("/app-sign-ins/{sign_in_id}", status_code=204)
def end_my_app_sign_in(sign_in_id: int, user: m.User = Depends(require_user), db: Session = Depends(get_db)):
    if not app_tokens.end(db, user.id, sign_in_id):
        raise HTTPException(404, "sign-in not found")
    audit.record(db, user, "user.app_sign_out", user.email, f"sign-in {sign_in_id}")


@router.get("/app-sync")
def app_sync_available():
    return {"available": mdm.available()}


@router.post("/devices/{device_id}/sync", status_code=202)
def sync_my_device(device_id: int, user: m.User = Depends(require_user), db: Session = Depends(get_db)):
    e = mdm.for_device(db, _own_device(db, user, device_id).id)
    if e is None:
        raise HTTPException(409, "app sync is not installed on this device")
    mdm.sync_now(db, e)
    return {}


@router.patch("/devices/{device_id}")
def rename_my_device(device_id: int, body: schemas.DeviceRename, user: m.User = Depends(require_user),
                     db: Session = Depends(get_db)):
    return schemas.device_out(_rename(db, user, _own_device(db, user, device_id), body.name))


def _rename(db, actor, d: m.Device, name: str) -> m.Device:
    clean = schemas.clean_device_name(name)
    if clean is None:
        raise HTTPException(400, "name must be 1 to 50 characters")
    if clean != d.name:
        old = d.name
        d.name = clean
        db.commit()
        audit.record(db, actor, "device.rename", d.udid, f"{old!r} -> {clean!r}"[:500])
    return d


@router.get("/apps")
def list_apps(db: Session = Depends(get_db)):
    from .feedback import rating_summaries
    ratings = rating_summaries(db)
    out = []
    for a in db.scalars(select(m.App).order_by(m.App.name)).all():
        pv = published_version(db, a.id)
        if pv:
            out.append(schemas.app_out(a, pv, ratings.get(a.id)))
    return out


def _get_published(db, app_id: int):
    a = db.get(m.App, app_id)
    pv = published_version(db, app_id) if a else None
    if not pv:
        raise HTTPException(404, "app not found")
    return a, pv


@router.get("/apps/{app_id}")
def get_app(app_id: int, db: Session = Depends(get_db)):
    from .feedback import rating_summaries
    a, pv = _get_published(db, app_id)
    return schemas.app_out(a, pv, rating_summaries(db, [a.id]).get(a.id))


@router.get("/apps/{app_id}/icon")
def get_icon(app_id: int, db: Session = Depends(get_db)):
    _get_published(db, app_id)
    found = icons.cached(app_id)
    if found is None:
        raise HTTPException(404, "no icon")
    path, media_type = found
    return FileResponse(path, media_type=media_type, headers={
        "Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox"})


class InstallLinkIn(BaseModel):
    device_id: int | None = None


class InstallIn(BaseModel):
    device_id: int
    version_id: int | None = None


def _own_device(db, user: m.User, device_id: int) -> m.Device:
    d = db.get(m.Device, device_id)
    if d is None or d.user_id != user.id:
        raise HTTPException(404, "device not found")
    return d


@router.get("/installs")
def my_installs(device_id: int, user: m.User = Depends(require_user), db: Session = Depends(get_db)):
    return installs.listed(db, _own_device(db, user, device_id).id)


@router.get("/install-device")
def install_device(t: str, user: m.User = Depends(require_user), db: Session = Depends(get_db)):
    tok = install_tokens.verify_token(t)
    if tok is None or tok.user_id != user.id:
        raise HTTPException(404, "unknown install link")
    return {"device_id": installs.device_seen(db, tok, t)}


@router.put("/installs/{app_id}")
def mark_installed(app_id: int, body: InstallIn, user: m.User = Depends(require_user), db: Session = Depends(get_db)):
    d = _own_device(db, user, body.device_id)
    if db.get(m.App, app_id) is None:
        raise HTTPException(404, "app not found")
    ver = None
    if body.version_id is not None:
        ver = db.get(m.AppVersion, body.version_id)
        if ver is None or ver.app_id != app_id or ver.status not in installs.RELEASED:
            raise HTTPException(404, "version not found")
    return installs.out(installs.save(db, d.id, app_id, ver), ver)


@router.delete("/installs/{app_id}", status_code=204)
def unmark_installed(app_id: int, device_id: int, user: m.User = Depends(require_user), db: Session = Depends(get_db)):
    installs.remove(db, _own_device(db, user, device_id).id, app_id)


@router.post("/apps/{app_id}/install-link")
def install_link(app_id: int, body: InstallLinkIn | None = None, user: m.User = Depends(require_user),
                 db: Session = Depends(get_db)):
    a, pv = _get_published(db, app_id)
    device_id = _own_device(db, user, body.device_id).id if body and body.device_id is not None else 0
    # iOS refuses an Ad Hoc install on a device that is not in the profile; say so up front (admins too)
    if db.scalar(select(m.Device.id).where(m.Device.user_id == user.id, m.Device.status == "approved").limit(1)) is None:
        raise HTTPException(409, "no approved device")
    token, exp = install_tokens.make_token(a.id, pv.id, user.id, device_id)
    manifest_url = f"{settings.base_url}/manifest/{a.id}.plist?t={token}"
    return {"itms_url": "itms-services://?action=download-manifest&url=" + quote(manifest_url, safe=""),
            "manifest_url": manifest_url,
            "expires_at": datetime.fromtimestamp(exp, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}

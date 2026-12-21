from datetime import datetime, timezone
from urllib.parse import quote
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..config import settings
from ..db import get_db
from ..deps import api_deps, require_user
from .. import models as m, schemas
from ..services import audit, icons, install_tokens

router = APIRouter(prefix="/api", dependencies=api_deps)


def published_version(db, app_id: int):
    return db.scalar(select(m.AppVersion).where(m.AppVersion.app_id == app_id,
                                                m.AppVersion.status == "published")
                     .order_by(m.AppVersion.id.desc()))


@router.get("/devices/mine")
def my_devices(user: m.User = Depends(require_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(m.Device).where(m.Device.user_id == user.id).order_by(m.Device.id)).all()
    return [schemas.device_out(d) for d in rows]


@router.patch("/devices/{device_id}")
def rename_my_device(device_id: int, body: schemas.DeviceRename, user: m.User = Depends(require_user),
                     db: Session = Depends(get_db)):
    d = db.get(m.Device, device_id)
    if d is None or d.user_id != user.id:
        raise HTTPException(404, "device not found")
    return schemas.device_out(_rename(db, user, d, body.name))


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


@router.post("/apps/{app_id}/install-link")
def install_link(app_id: int, user: m.User = Depends(require_user), db: Session = Depends(get_db)):
    a, pv = _get_published(db, app_id)
    # iOS refuses an Ad Hoc install on a device that is not in the profile; say so up front (admins too)
    if db.scalar(select(m.Device.id).where(m.Device.user_id == user.id, m.Device.status == "approved").limit(1)) is None:
        raise HTTPException(409, "no approved device")
    token, exp = install_tokens.make_token(a.id, pv.id)
    manifest_url = f"{settings.base_url}/manifest/{a.id}.plist?t={token}"
    return {"itms_url": "itms-services://?action=download-manifest&url=" + quote(manifest_url, safe=""),
            "manifest_url": manifest_url,
            "expires_at": datetime.fromtimestamp(exp, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}

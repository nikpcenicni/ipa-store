from datetime import datetime, timezone
from urllib.parse import quote
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..config import settings
from ..db import get_db
from ..deps import api_deps, require_user
from .. import models as m, schemas
from ..services import install_tokens

router = APIRouter(prefix="/api", dependencies=api_deps)


def published_version(db, app_id: int):
    return db.scalar(select(m.AppVersion).where(m.AppVersion.app_id == app_id,
                                                m.AppVersion.status == "published")
                     .order_by(m.AppVersion.id.desc()))


@router.get("/devices/mine")
def my_devices(user: m.User = Depends(require_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(m.Device).where(m.Device.user_id == user.id).order_by(m.Device.id)).all()
    return [schemas.device_out(d) for d in rows]


@router.get("/apps")
def list_apps(db: Session = Depends(get_db)):
    out = []
    for a in db.scalars(select(m.App).order_by(m.App.name)).all():
        pv = published_version(db, a.id)
        if pv:
            out.append(schemas.app_out(a, pv))
    return out


def _get_published(db, app_id: int):
    a = db.get(m.App, app_id)
    pv = published_version(db, app_id) if a else None
    if not pv:
        raise HTTPException(404, "app not found")
    return a, pv


@router.get("/apps/{app_id}")
def get_app(app_id: int, db: Session = Depends(get_db)):
    a, pv = _get_published(db, app_id)
    return schemas.app_out(a, pv)


@router.post("/apps/{app_id}/install-link")
def install_link(app_id: int, db: Session = Depends(get_db)):
    a, pv = _get_published(db, app_id)
    token, exp = install_tokens.make_token(a.id, pv.id)
    manifest_url = f"{settings.base_url}/manifest/{a.id}.plist?t={token}"
    return {"itms_url": "itms-services://?action=download-manifest&url=" + quote(manifest_url, safe=""),
            "manifest_url": manifest_url,
            "expires_at": datetime.fromtimestamp(exp, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}

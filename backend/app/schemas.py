"""Plain-dict serializers matching docs/api-contract.md shapes + request bodies."""
from datetime import datetime
from typing import Literal
from pydantic import BaseModel
from .config import settings
from . import models as m


def iso(dt: datetime | None):
    if dt is None:
        return None
    return dt.replace(microsecond=0).isoformat() + "Z"


class SourceIn(BaseModel):
    kind: Literal["altstore", "github"] = "altstore"
    name: str = ""
    url: str
    asset_pattern: str = "*.ipa"
    include_prereleases: bool = False


class GithubPreviewIn(BaseModel):
    url: str
    asset_pattern: str = "*.ipa"
    include_prereleases: bool = False


class AssignIn(BaseModel):
    email: str | None = None


class AppPatch(BaseModel):
    replaces_app: str | None = None


def device_out(d: m.Device, with_email=False, claim_email: str | None = None):
    out = {"id": d.id, "udid": d.udid, "name": d.name, "model": d.model,
           "os_version": d.os_version, "serial": d.serial, "status": d.status,
           "user_id": d.user_id, "created_at": iso(d.created_at), "approved_at": iso(d.approved_at)}
    if with_email:
        out["user_email"] = d.user.email if d.user else None
        out["claim_email"] = claim_email
    return out


def version_out(v: m.AppVersion, with_app_name=False):
    out = {"id": v.id, "app_id": v.app_id, "version": v.version,
           "build_version": v.build_version or None, "status": v.status, "size": v.size,
           "sha256": v.sha256, "source_id": v.source_id, "download_url": v.download_url,
           "created_at": iso(v.created_at), "signed_at": iso(v.signed_at), "error": v.error,
           "notes": v.notes, "released_at": iso(v.released_at)}
    if with_app_name:
        out["app_name"] = v.app.name if v.app else None
    return out


def app_out(a: m.App, published: m.AppVersion | None):
    from .services import icons
    return {"id": a.id, "bundle_id": a.bundle_id, "name": a.name, "developer": a.developer,
            "icon_url": icons.public_url(a.id), "description": a.description, "replaces_app": a.replaces_app or None,
            "published_version": version_out(published) if published else None}


def source_out(s: m.Source):
    kind = s.kind or "altstore"
    gh = kind == "github"
    return {"id": s.id, "name": s.name, "url": s.url, "last_synced_at": iso(s.last_synced_at),
            "last_status": s.last_status, "etag": s.etag, "kind": kind,
            "asset_pattern": (s.asset_pattern or "*.ipa") if gh else None,
            "include_prereleases": bool(s.include_prereleases) if gh else False,
            "app_id": s.app_id if gh else None}


def admin_app_out(a: m.App, versions: list):
    from .services import icons
    return {"id": a.id, "bundle_id": a.bundle_id, "name": a.name, "developer": a.developer,
            "icon_url": f"/api/admin/apps/{a.id}/icon" if icons.cached(a.id) else None,
            "description": a.description, "replaces_app": a.replaces_app or None,
            "source_ids": sorted({v.source_id for v in versions}, key=lambda x: (x is None, x or 0)),
            "versions": [version_out(v) for v in versions]}


def user_summary_out(u: m.User, counts: dict):
    return {"id": u.id, "email": u.email, "name": u.name, "is_admin": u.is_admin,
            "created_at": iso(u.created_at), "last_login_at": iso(u.last_login_at),
            "devices": {k: counts.get(k, 0) for k in ("pending", "approved", "rejected", "disabled")}}


def job_out(j: m.SignJob):
    return {"id": j.id, "kind": j.kind, "status": j.status, "target_version_id": j.target_version_id,
            "created_at": iso(j.created_at), "started_at": iso(j.started_at),
            "finished_at": iso(j.finished_at), "log": j.log, "error": j.error}


def quota(db) -> dict:
    from sqlalchemy import select, func
    counted = db.scalar(select(func.count()).select_from(m.Device)
                        .where(m.Device.status.in_(("approved", "disabled")))) or 0
    return {"counted": counted, "limit": settings.device_limit, "warn_at": settings.device_warn,
            "warning": counted >= settings.device_warn, "blocked": counted >= settings.device_limit}

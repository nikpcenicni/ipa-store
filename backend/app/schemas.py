"""Plain-dict serializers matching docs/api-contract.md shapes + request bodies."""
import re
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
    auto_sign: bool = False
    auto_publish: bool = False
    app_id: int | None = None  # github only: link the repository to this existing app


class SourcePatch(BaseModel):
    name: str | None = None
    auto_sign: bool | None = None
    auto_publish: bool | None = None


class GithubPreviewIn(BaseModel):
    url: str
    asset_pattern: str = "*.ipa"
    include_prereleases: bool = False


class DeviceRename(BaseModel):
    name: str


class AssignIn(BaseModel):
    email: str | None = None


CATEGORIES = ("developer", "entertainment", "games", "lifestyle", "other", "photo-video", "social", "utilities")


class AppPatch(BaseModel):
    replaces_app: str | None = None
    category: str | None = None
    signing_bundle_id: str | None = None


# Reverse-DNS bundle ID: two or more labels of letters, digits and "-" (Apple's App ID character set and limit)
BUNDLE_ID_RE = re.compile(r"^[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$")
MAX_BUNDLE_ID = 155


def signing_bundle_id_of(a: m.App) -> str:
    """The bundle ID the next sign of this app uses."""
    return a.signing_bundle_id or a.bundle_id


def resign_needed(a: m.App, versions: list) -> bool:
    want = signing_bundle_id_of(a)
    return any(v.status in ("signed", "published") and (v.signed_bundle_id or a.bundle_id) != want
               for v in versions)


def category_of(a: m.App) -> str | None:
    return a.category or a.source_category or None


def clean_device_name(name: str) -> str | None:
    """Trimmed, control characters as spaces, 1-50 characters (Apple's device name limit); None if invalid."""
    name = " ".join("".join(" " if ord(c) < 32 or ord(c) == 127 else c for c in name or "").split())
    return name if 1 <= len(name) <= 50 else None


def device_out(d: m.Device, with_email=False, claim_email: str | None = None):
    from .services import ios_builds
    out = {"id": d.id, "udid": d.udid, "name": d.name, "model": d.model,
           "os_version": d.os_version, "ios_version": ios_builds.version_for(d.os_version), "serial": d.serial, "status": d.status,
           "udid_verified": d.udid_verified,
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
           "notes": v.notes, "released_at": iso(v.released_at), "signed_bundle_id": v.signed_bundle_id,
           "uploaded": v.is_upload}
    if with_app_name:
        out["app_name"] = v.app.name if v.app else None
    return out


def app_out(a: m.App, published: m.AppVersion | None, rating: dict | None = None):
    from .services import icons
    return {"id": a.id, "bundle_id": a.bundle_id, "name": a.name, "developer": a.developer,
            "icon_url": icons.public_url(a.id), "description": a.description, "replaces_app": a.replaces_app or None,
            "category": category_of(a),
            "rating": rating or {"average": None, "count": 0, "histogram": {str(i): 0 for i in range(1, 6)}},
            "published_version": version_out(published) if published else None}


def source_out(s: m.Source):
    from .services import autosync
    kind = s.kind or "altstore"
    gh = kind == "github"
    return {"id": s.id, "name": s.name, "url": s.url, "last_synced_at": iso(s.last_synced_at),
            "last_status": s.last_status, "etag": s.etag, "kind": kind,
            "asset_pattern": (s.asset_pattern or "*.ipa") if gh else None,
            "include_prereleases": bool(s.include_prereleases) if gh else False,
            "app_id": s.app_id if gh else None,
            "auto_sign": bool(s.auto_sign), "auto_publish": bool(s.auto_sign and s.auto_publish),
            "last_auto_sync_at": iso(s.last_auto_sync_at), "next_auto_sync_at": iso(autosync.next_run_at())}


def source_ids_of(versions: list, fed_by: int | None) -> list:
    """The sources an app belongs to. Uploads don't count once a source feeds it: it is listed there only."""
    ids = {v.source_id for v in versions if v.source_id is not None} | ({fed_by} if fed_by is not None else set())
    return sorted(ids) or [None]


def admin_app_out(a: m.App, versions: list, installs: dict | None = None, fed_by: int | None = None):
    from .services import icons
    return {"id": a.id, "bundle_id": a.bundle_id, "name": a.name, "developer": a.developer,
            "icon_url": f"/api/admin/apps/{a.id}/icon" if icons.cached(a.id) else None,
            "description": a.description, "replaces_app": a.replaces_app or None,
            "category": category_of(a), "source_category": a.source_category or None,
            "category_override": bool(a.category),
            "source_ids": source_ids_of(versions, fed_by),
            "versions": [version_out(v) for v in versions],
            "installs": installs or {"devices": 0, "synced": 0},
            "signing_bundle_id": a.signing_bundle_id or None, "resign_needed": resign_needed(a, versions)}


def user_summary_out(u: m.User, counts: dict, app_sign_ins: int = 0):
    return {"id": u.id, "email": u.email, "name": u.name, "is_admin": u.is_admin,
            "created_at": iso(u.created_at), "last_login_at": iso(u.last_login_at),
            "devices": {k: counts.get(k, 0) for k in ("pending", "approved", "rejected", "disabled")},
            "app_sign_ins": app_sign_ins}


def job_out(j: m.SignJob):
    return {"id": j.id, "kind": j.kind, "status": j.status, "target_version_id": j.target_version_id,
            "created_at": iso(j.created_at), "started_at": iso(j.started_at),
            "finished_at": iso(j.finished_at), "log": j.log, "error": j.error, "auto": j.auto}


def quota(db) -> dict:
    from sqlalchemy import select, func
    counted = db.scalar(select(func.count()).select_from(m.Device)
                        .where(m.Device.status.in_(("approved", "disabled")))) or 0
    return {"counted": counted, "limit": settings.device_limit, "warn_at": settings.device_warn,
            "warning": counted >= settings.device_warn, "blocked": counted >= settings.device_limit}

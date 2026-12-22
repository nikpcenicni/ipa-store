"""AltStore-format source sync + allow-listed, size-capped downloads."""
import hashlib
import json
import logging
import os
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from urllib.parse import urlparse, urljoin
import httpx
from sqlalchemy import select
from ..config import settings
from .. import models as m
from ..schemas import CATEGORIES
from . import stats, notify, versions as versions_mod

log = logging.getLogger(__name__)
MAX_REDIRECTS = 5


class HostNotAllowed(ValueError):
    pass


class SyncError(RuntimeError):
    pass


def client_factory() -> httpx.Client:  # tests monkeypatch this
    return httpx.Client(timeout=httpx.Timeout(30.0, read=120.0), follow_redirects=False)


def check_url(url: str):
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise HostNotAllowed(f"invalid URL: {url}")
    if p.scheme != "https" and not settings.source_allow_http:
        # IPAs are signed with the distribution certificate: never fetch them over a tamperable channel
        raise HostNotAllowed(f"only https URLs are allowed: {url}")
    if p.hostname.lower() not in settings.source_allowed_hosts:
        raise HostNotAllowed(f"host not allowed: {p.hostname}")


@contextmanager
def open_stream(client: httpx.Client, url: str, headers: dict | None = None):
    """GET with manual redirect following; every hop must be an allowed host.
    An Authorization header is only ever sent to the host it was meant for."""
    headers = dict(headers or {})
    first_host = (urlparse(url).hostname or "").lower()
    for _ in range(MAX_REDIRECTS + 1):
        check_url(url)
        if (urlparse(url).hostname or "").lower() != first_host:
            headers = {k: v for k, v in headers.items() if k.lower() != "authorization"}
        cm = client.stream("GET", url, headers=headers)
        resp = cm.__enter__()
        if resp.is_redirect and resp.headers.get("location"):
            nxt = urljoin(url, resp.headers["location"])
            cm.__exit__(None, None, None)
            url = nxt
            continue
        try:
            yield resp
        finally:
            cm.__exit__(None, None, None)
        return
    raise SyncError("too many redirects")


def download_ipa(url: str, raw_dir: str) -> tuple[str, int, str]:
    """Stream to disk; returns (sha256, size, path). Reuses identical existing raw file."""
    os.makedirs(raw_dir, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=raw_dir, suffix=".part")
    h = hashlib.sha256()
    size = 0
    try:
        with os.fdopen(fd, "wb") as out, client_factory() as client, open_stream(client, url) as r:
            if r.status_code != 200:
                raise SyncError(f"download failed: HTTP {r.status_code}")
            cl = r.headers.get("content-length")
            if cl and cl.isdigit() and int(cl) > settings.max_download_bytes:
                raise SyncError("IPA exceeds size limit")
            for chunk in r.iter_bytes(1024 * 1024):
                size += len(chunk)
                if size > settings.max_download_bytes:
                    raise SyncError("IPA exceeds size limit")
                h.update(chunk)
                out.write(chunk)
        sha = h.hexdigest()
        final = os.path.join(raw_dir, f"{sha}.ipa")
        if os.path.exists(final):
            os.unlink(tmp)
        else:
            os.replace(tmp, final)
        return sha, size, final
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _fetch_json(client, url, etag):
    headers = {"Accept": "application/json"}
    if etag:
        headers["If-None-Match"] = etag
    with open_stream(client, url, headers) as r:
        if r.status_code == 304:
            return 304, None, None
        if r.status_code != 200:
            raise SyncError(f"HTTP {r.status_code}")
        buf = bytearray()
        for chunk in r.iter_bytes(65536):
            buf += chunk
            if len(buf) > settings.max_source_json_bytes:
                raise SyncError("source JSON too large")
        return 200, bytes(buf), r.headers.get("etag")


def _s(v) -> str:
    return v if isinstance(v, str) else ""


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _date(v) -> datetime | None:
    """ISO-8601 date or datetime → naive UTC, else None."""
    if not isinstance(v, str) or not v.strip():
        return None
    try:
        d = datetime.fromisoformat(v.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return d.astimezone(timezone.utc).replace(tzinfo=None) if d.tzinfo else d


def _parse_apps(doc: dict, db, source: m.Source) -> int:
    new = 0
    for a in doc.get("apps") or []:
        if not isinstance(a, dict) or not _s(a.get("bundleIdentifier")):
            continue
        app = db.scalar(select(m.App).where(m.App.bundle_id == a["bundleIdentifier"]))
        if app is None:
            app = m.App(bundle_id=a["bundleIdentifier"])
            db.add(app)
        app.name = _s(a.get("name")) or app.name or app.bundle_id
        app.developer = _s(a.get("developerName")) or app.developer or ""
        icon = _s(a.get("iconURL")) or app.icon_url or ""
        if app.id is not None and icon != (app.icon_url or ""):
            from . import icons
            icons.drop(app.id)  # re-fetched from the new URL after this sync
        app.icon_url = icon
        app.description = _s(a.get("localizedDescription")) or app.description or ""
        cat = _s(a.get("category")).strip().lower()
        if cat in CATEGORIES:
            app.source_category = cat
        db.flush()
        versions = [v for v in (a.get("versions") or []) if isinstance(v, dict)]
        if not versions and a.get("version") and a.get("downloadURL"):  # legacy format
            versions = [{"version": a["version"], "buildVersion": a.get("buildVersion"),
                         "downloadURL": a["downloadURL"], "size": a.get("size"),
                         "localizedDescription": a.get("versionDescription"), "date": a.get("versionDate")}]
        for v in versions:
            ver, url = _s(v.get("version")), _s(v.get("downloadURL"))
            if not ver or not url:
                continue
            build = _s(v.get("buildVersion"))
            same = [x for x in db.scalars(select(m.AppVersion).where(m.AppVersion.app_id == app.id, m.AppVersion.version == ver))
                    if x.build_version == build or (not build and x.is_upload)]  # many sources give no build number
            if same:
                orphan = next((x for x in same if x.source_id is None), None)
                if orphan is not None and not any(x.source_id == source.id for x in same):
                    versions_mod.take_over(orphan, source.id, url, _s(v.get("localizedDescription"))[:10000] or None, _date(v.get("date")))
                continue
            db.add(m.AppVersion(app_id=app.id, version=ver, build_version=build, status="new",
                                size=_int(v.get("size")), source_id=source.id, download_url=url,
                                notes=_s(v.get("localizedDescription"))[:10000] or None,
                                released_at=_date(v.get("date"))))
            new += 1
    return new


def sync_source(db, source: m.Source) -> dict:
    """Returns {"new_versions": int, "not_modified": bool}. Raises HostNotAllowed/SyncError.
    After a successful sync, icons not cached yet are fetched (failures only logged)."""
    if source.kind == "github":
        from . import github
        return github.sync(db, source)
    result = _sync_source(db, source)
    from . import icons
    icons.cache_missing(db)
    return result


def _sync_source(db, source: m.Source) -> dict:
    try:
        with client_factory() as client:
            # versions without a source may be ones this source offers: read it in full, not only when it changed
            unclaimed = db.scalar(select(m.AppVersion.id).where(m.AppVersion.source_id.is_(None)).limit(1)) is not None
            status, body, etag = _fetch_json(client, source.url, None if unclaimed else source.etag)
        source.last_synced_at = m.utcnow()
        if status == 304:
            source.last_status = "not_modified"
            db.commit()
            stats.inc_sync("not_modified")
            return {"new_versions": 0, "not_modified": True}
        digest = hashlib.sha256(body).hexdigest()
        if etag:
            source.etag = etag
        unchanged = digest == source.body_sha256
        if unchanged and not unclaimed:
            source.last_status = "not_modified"
            db.commit()
            stats.inc_sync("not_modified")
            return {"new_versions": 0, "not_modified": True}
        try:
            doc = json.loads(body)
        except ValueError as e:
            raise SyncError(f"invalid JSON: {e}") from e
        if not isinstance(doc, dict):
            raise SyncError("source JSON must be an object")
        new = _parse_apps(doc, db, source)
        source.body_sha256 = digest
        if unchanged and not new:
            source.last_status = "not_modified"
            db.commit()
            stats.inc_sync("not_modified")
            return {"new_versions": 0, "not_modified": True}
        source.last_status = f"ok: {new} new version(s)"
        db.commit()
        stats.inc_sync("ok")
        if new:
            notify.send("New app versions", f"{new} new version(s) detected from {source.name}")
        return {"new_versions": new, "not_modified": False}
    except (HostNotAllowed, SyncError, httpx.HTTPError) as e:
        db.rollback()
        source.last_status = f"error: {e}"[:500]
        source.last_synced_at = m.utcnow()
        db.commit()
        stats.inc_sync("error")
        if isinstance(e, httpx.HTTPError):
            raise SyncError(str(e)) from e
        raise

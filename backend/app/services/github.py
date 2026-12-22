"""GitHub sources: apps published as release assets without an AltStore source.json.

Reads https://api.github.com/repos/{owner}/{repo}/releases through the same allowlist, https and redirect
checks as every other fetch. GITHUB_TOKEN, when set, is sent only to api.github.com and never logged.
"""
import fnmatch
import json
import os
import re
from datetime import datetime
from urllib.parse import urlparse

import httpx
from sqlalchemy import select

from ..config import settings
from .. import models as m
from . import notify, source_sync, stats, versions as vsort

API = "https://api.github.com"
API_HOST = "api.github.com"
MAX_NOTES = 10000
_NAME = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")


class BadRepo(ValueError):
    pass


class RepoNotFound(LookupError):
    pass


def parse_repo(text: str) -> tuple[str, str]:
    """owner/repo, github.com/owner/repo or https://github.com/owner/repo[.git][/...] → (owner, repo)."""
    t = (text or "").strip()
    if "://" in t:
        p = urlparse(t)
        if (p.hostname or "").lower() not in ("github.com", "www.github.com"):
            raise BadRepo("not a github.com URL")
        t = p.path
    else:
        t = re.sub(r"^(www\.)?github\.com/", "", t, flags=re.I)
    parts = [x for x in t.strip("/").split("/") if x]
    if len(parts) < 2:
        raise BadRepo("expected owner/repo")
    owner, repo = parts[0], re.sub(r"\.git$", "", parts[1])
    if not _NAME.match(owner) or not _NAME.match(repo) or repo in (".", ".."):
        raise BadRepo("invalid owner or repository name")
    return owner, repo


def canonical_url(owner: str, repo: str) -> str:
    return f"https://github.com/{owner}/{repo}"


def releases_url(owner: str, repo: str) -> str:
    return f"{API}/repos/{owner}/{repo}/releases?per_page=50"


def check_hosts():
    """api.github.com must be allowed; raises source_sync.HostNotAllowed otherwise."""
    source_sync.check_url(f"{API}/")


def _headers(etag: str | None = None) -> dict:
    h = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
         "User-Agent": "ipa-store"}
    if settings.github_token:
        h["Authorization"] = f"Bearer {settings.github_token}"
    if etag:
        h["If-None-Match"] = etag
    return h


def fetch_releases(client: httpx.Client, owner: str, repo: str, etag: str | None = None):
    """(status, releases list | None, etag). Raises RepoNotFound, SyncError, HostNotAllowed."""
    with source_sync.open_stream(client, releases_url(owner, repo), _headers(etag)) as r:
        if r.status_code == 304:
            return 304, None, etag
        if r.status_code == 404:
            raise RepoNotFound(f"repository {owner}/{repo} not found (or private)")
        if r.status_code in (403, 429) and r.headers.get("x-ratelimit-remaining") == "0":
            raise source_sync.SyncError("GitHub API rate limit reached; set GITHUB_TOKEN or try again later")
        if r.status_code != 200:
            raise source_sync.SyncError(f"GitHub HTTP {r.status_code}")
        buf = bytearray()
        for chunk in r.iter_bytes(65536):
            buf += chunk
            if len(buf) > settings.max_source_json_bytes:
                raise source_sync.SyncError("GitHub response too large")
        new_etag = r.headers.get("etag")
    try:
        doc = json.loads(bytes(buf))
    except ValueError as e:
        raise source_sync.SyncError(f"invalid JSON from GitHub: {e}") from e
    if not isinstance(doc, list):
        raise source_sync.SyncError("unexpected GitHub response")
    return 200, doc, new_etag


def _tag_version(tag: str) -> str:
    return re.sub(r"^[vV](?=\d)", "", tag.strip())[:64] or tag[:64]


def _dt(s) -> datetime | None:
    if not isinstance(s, str):
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def matching(releases: list, pattern: str, include_pre: bool) -> list[dict]:
    """One item per usable release, in GitHub's order (newest first)."""
    pat = (pattern or "*.ipa").lower()
    out = []
    for rel in releases:
        if not isinstance(rel, dict) or rel.get("draft"):
            continue
        if rel.get("prerelease") and not include_pre:
            continue
        tag = rel.get("tag_name")
        if not isinstance(tag, str) or not tag.strip():
            continue
        for a in rel.get("assets") or []:
            if not isinstance(a, dict):
                continue
            name, url = a.get("name"), a.get("browser_download_url")
            if isinstance(name, str) and isinstance(url, str) and fnmatch.fnmatchcase(name.lower(), pat):
                body = rel.get("body") if isinstance(rel.get("body"), str) else ""
                out.append({"tag": tag, "version": _tag_version(tag), "asset": name, "url": url,
                            "size": a.get("size") if isinstance(a.get("size"), int) else None,
                            "published_at": rel.get("published_at") if isinstance(rel.get("published_at"), str) else None,
                            "prerelease": bool(rel.get("prerelease")), "notes": body.strip()[:MAX_NOTES] or None})
                break
    return out


def preview(spec: str, pattern: str | None, include_pre: bool) -> dict:
    owner, repo = parse_repo(spec)
    check_hosts()
    try:
        with source_sync.client_factory() as client:
            _, rels, _ = fetch_releases(client, owner, repo)
    except httpx.HTTPError as e:
        raise source_sync.SyncError(str(e)) from e
    items = matching(rels, pattern or "*.ipa", include_pre)
    usable = [r for r in rels if isinstance(r, dict) and not r.get("draft")]
    return {"repo": f"{owner}/{repo}", "releases": len(usable), "matching": len(items),
            "items": [{k: it[k] for k in ("tag", "version", "asset", "size", "published_at", "prerelease")}
                      for it in items[:5]]}


def placeholder_bundle(owner: str, repo: str) -> str:
    return f"github:{owner}/{repo}"


def is_placeholder(app: m.App | None) -> bool:
    return bool(app and app.bundle_id.startswith("github:"))


def _app_for(db, source: m.Source, owner: str, repo: str) -> m.App:
    app = db.get(m.App, source.app_id) if source.app_id else None
    if app is None:
        bid = placeholder_bundle(owner, repo)
        app = db.scalar(select(m.App).where(m.App.bundle_id == bid))
        if app is None:
            app = m.App(bundle_id=bid, name=repo, developer=owner)
            db.add(app)
            db.flush()
        source.app_id = app.id
    return app


def _settle_old_duplicates(db, source: m.Source):
    """Until 0.5.0 a release equal to an uploaded version stayed in the list as failed. Give the upload to the source."""
    from . import ipa_info, signer
    for v in db.scalars(select(m.AppVersion).where(m.AppVersion.source_id == source.id, m.AppVersion.status == "failed",
                                                   m.AppVersion.error.like("same IPA as version%"))).all():
        path = signer.raw_path(v.sha256) if v.sha256 else ""
        if not os.path.exists(path):
            continue
        try:
            upload = _same(db, v.app, v, ipa_info.read_info(path))
        except ipa_info.BadIpa:
            continue
        if upload is not None and upload.source_id is None:
            _give_to_source(db, upload, v)


def sync(db, source: m.Source) -> dict:
    owner, repo = parse_repo(source.url)
    _settle_old_duplicates(db, source)
    try:
        with source_sync.client_factory() as client:
            status, rels, etag = fetch_releases(client, owner, repo, source.etag)
        source.last_synced_at = m.utcnow()
        if status == 304:
            source.last_status = "not_modified"
            db.commit()
            stats.inc_sync("not_modified")
            return {"new_versions": 0, "not_modified": True}
        app = _app_for(db, source, owner, repo)
        known = set(db.scalars(select(m.AppVersion.download_url).where(m.AppVersion.app_id == app.id)))
        new = 0
        for v in db.scalars(select(m.AppVersion).where(m.AppVersion.app_id == app.id, m.AppVersion.source_id.is_(None),
                                                       m.AppVersion.download_url.startswith(f"{source.url}/", autoescape=True))):
            v.source_id = source.id  # its own releases, from before the source was deleted and added again
        for it in matching(rels, source.asset_pattern or "*.ipa", bool(source.include_prereleases)):
            if it["url"] in known:
                continue
            build = ""
            while db.scalar(select(m.AppVersion.id).where(m.AppVersion.app_id == app.id,
                                                          m.AppVersion.version == it["version"],
                                                          m.AppVersion.build_version == build)):
                build = f"{build}-" if build else "-"  # same tag re-released with a new asset: keep both
            db.add(m.AppVersion(app_id=app.id, version=it["version"], build_version=build, status="new",
                                size=it["size"], source_id=source.id, download_url=it["url"],
                                notes=it["notes"], released_at=_dt(it["published_at"])))
            known.add(it["url"])
            new += 1
        if etag:
            source.etag = etag
        source.last_status = f"ok: {new} new version(s)"
        db.commit()
        stats.inc_sync("ok")
        if new:
            notify.send("New app versions", f"{new} new version(s) detected from {source.name}")
        return {"new_versions": new, "not_modified": False}
    except (source_sync.HostNotAllowed, source_sync.SyncError, RepoNotFound, httpx.HTTPError) as e:
        db.rollback()
        source.last_status = f"error: {e}"[:500]
        source.last_synced_at = m.utcnow()
        db.commit()
        stats.inc_sync("error")
        if isinstance(e, (httpx.HTTPError, RepoNotFound)):
            raise source_sync.SyncError(str(e)) from e
        raise


class NotThisApp(ValueError):
    """The release asset cannot become a version of the source's (linked or identified) app."""


class SameAsUpload(Exception):
    """The release is a version an admin had uploaded. That one now belongs to the source; the release's own entry is gone."""

    def __init__(self, version: m.AppVersion):
        super().__init__(f"same as the uploaded version {version.version}")
        self.version = version


def _same(db, app: m.App, version: m.AppVersion, info: dict):
    """Another version of the app from elsewhere with the same file, or the same version and build."""
    same = (m.AppVersion.version == info["version"]) & (m.AppVersion.build_version == info["build_version"])
    if version.sha256:
        same = same | (m.AppVersion.sha256 == version.sha256)
    return db.scalar(select(m.AppVersion).where(
        m.AppVersion.app_id == app.id, m.AppVersion.id != version.id, same,
        m.AppVersion.source_id.is_(None) | (m.AppVersion.source_id != version.source_id))
        .order_by(m.AppVersion.source_id.is_not(None)).limit(1))


def _give_to_source(db, upload: m.AppVersion, release: m.AppVersion):
    vsort.take_over(upload, release.source_id, release.download_url, release.notes, release.released_at)
    db.delete(release)
    db.commit()


def _check_identified(db, app: m.App, version: m.AppVersion, info: dict):
    """For an app that is not a placeholder (linked, or identified earlier): the IPA must be that app, and must not
    repeat a version that came from another source. Changes nothing. An uploaded one is handled by adopt_ipa_info."""
    if info["bundle_id"] != app.bundle_id:
        raise NotThisApp(f"release asset is {info['bundle_id']}, linked app is {app.bundle_id}")
    other = _same(db, app, version, info)
    if other is not None and other.source_id is not None:
        build = f" ({other.build_version})" if other.build_version else ""
        raise NotThisApp(f"same IPA as version {other.version}{build}, not signed again")


def adopt_ipa_info(db, version: m.AppVersion, info: dict, log):
    """After a GitHub version is downloaded: take version numbers from Info.plist and give a placeholder app its
    real bundle id (merging into an existing app with that id). For a linked or already identified app, refuse an
    IPA with another bundle id or one that duplicates a version of another source (NotThisApp); nothing is changed. A
    release that was uploaded before raises SameAsUpload, with the uploaded version now belonging to the source."""
    app = db.get(m.App, version.app_id)
    if not is_placeholder(app):
        _check_identified(db, app, version, info)
    else:
        existing = db.scalar(select(m.App).where(m.App.bundle_id == info["bundle_id"]))
        if existing is None:
            app.bundle_id, app.name = info["bundle_id"], info["name"] or app.name
            log(f"app identified from Info.plist: {info['bundle_id']}")
        else:
            for v in db.scalars(select(m.AppVersion).where(m.AppVersion.app_id == app.id)):
                v.app_id = existing.id
            for s in db.scalars(select(m.Source).where(m.Source.app_id == app.id)):
                s.app_id = existing.id
            db.flush()
            db.delete(app)
            log(f"merged into existing app {info['bundle_id']}")
            app = existing
        db.flush()
    upload = _same(db, app, version, info)
    if upload is not None and upload.source_id is None:
        _give_to_source(db, upload, version)
        log(f"this release is the uploaded version {upload.version} ({upload.build_version}), which now belongs to the source")
        raise SameAsUpload(upload)
    dup = db.scalar(select(m.AppVersion.id).where(m.AppVersion.app_id == app.id, m.AppVersion.id != version.id,
                                                  m.AppVersion.version == info["version"],
                                                  m.AppVersion.build_version == info["build_version"]))
    if dup is None:
        version.version, version.build_version = info["version"][:64], info["build_version"][:64]
    db.commit()

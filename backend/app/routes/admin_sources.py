import hashlib
import os
import secrets
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import JSONResponse, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload
from ..config import settings
from ..db import get_db
from ..deps import admin_deps, require_admin
from .. import models as m, schemas
from ..services import audit, autosync, github, icons, installs, jobs, publish as publishing, source_sync, ipa_info, versions as vsort

router = APIRouter(prefix="/api/admin", dependencies=admin_deps)

VERSION_STATUSES = {"new", "downloading", "signing", "signed", "published", "superseded", "unpublished", "failed"}


@router.get("/sources")
def list_sources(db: Session = Depends(get_db)):
    return [schemas.source_out(s) for s in db.scalars(select(m.Source).order_by(m.Source.id))]


@router.post("/sources", status_code=201)
def add_source(body: schemas.SourceIn, admin: m.User = Depends(require_admin), db: Session = Depends(get_db)):
    if body.auto_publish and not body.auto_sign:
        raise HTTPException(400, "auto_publish needs auto_sign")
    if body.app_id is not None and body.kind != "github":
        raise HTTPException(400, "app_id is only valid for GitHub sources")
    if body.app_id is not None:
        _check_linkable(db, body.app_id)  # before the host checks, so a wrong app is reported first
    try:
        if body.kind == "github":
            owner, repo = github.parse_repo(body.url)
            github.check_hosts()
            url, default_name = github.canonical_url(owner, repo), f"{owner}/{repo}"
        else:
            source_sync.check_url(body.url)
            url = default_name = body.url
    except (source_sync.HostNotAllowed, github.BadRepo) as e:
        raise HTTPException(400, str(e))
    if db.scalar(select(m.Source).where(m.Source.url == url)):
        raise HTTPException(409, "source already exists")
    s = m.Source(name=body.name.strip()[:255] or default_name, url=url, kind=body.kind)
    if body.kind == "github":
        s.asset_pattern = body.asset_pattern.strip()[:255] or "*.ipa"
        s.include_prereleases = body.include_prereleases
        s.app_id = body.app_id  # set: the placeholder step is skipped (github._app_for)
    s.auto_sign, s.auto_publish = body.auto_sign, body.auto_publish
    db.add(s)
    db.commit()
    audit.record(db, admin, "source.add", str(s.id),
                 audit.safe_url(s.url) + (f" linked to app {s.app_id}" if body.app_id else ""))
    return schemas.source_out(s)


@router.patch("/sources/{source_id}")
def update_source(source_id: int, body: schemas.SourcePatch, admin: m.User = Depends(require_admin),
                  db: Session = Depends(get_db)):
    s = db.get(m.Source, source_id)
    if s is None:
        raise HTTPException(404, "source not found")
    sent = body.model_fields_set
    sign = bool(s.auto_sign) if body.auto_sign is None else body.auto_sign
    pub = bool(s.auto_publish) if body.auto_publish is None else body.auto_publish
    if pub and not sign:
        if body.auto_publish:  # explicitly asked for
            raise HTTPException(400, "auto_publish needs auto_sign")
        pub = False  # turning auto_sign off turns auto_publish off too
    if "name" in sent and (body.name or "").strip():
        s.name = body.name.strip()[:255]
    s.auto_sign, s.auto_publish = sign, pub
    db.commit()
    audit.record(db, admin, "source.update", str(s.id), f"auto_sign={sign} auto_publish={pub}")
    return schemas.source_out(s)


def _check_linkable(db: Session, app_id: int):
    """One app, one updating source: refuse placeholders and apps already fed by a source."""
    app = db.get(m.App, app_id)
    if app is None:
        raise HTTPException(404, "app not found")
    if github.is_placeholder(app):
        raise HTTPException(400, "this app is a GitHub placeholder; it already belongs to a GitHub source")
    other = db.scalar(select(m.Source).where(m.Source.kind == "github", m.Source.app_id == app_id))
    if other is not None:
        raise HTTPException(409, f"the GitHub source {other.name} already feeds this app")
    alt = db.scalar(select(m.Source).join(m.AppVersion, m.AppVersion.source_id == m.Source.id)
                    .where(m.AppVersion.app_id == app_id,
                           (m.Source.kind.is_(None)) | (m.Source.kind == "altstore")).limit(1))
    if alt is not None:
        raise HTTPException(409, f"the AltStore source {alt.name} already updates this app; "
                                 "an app can only have one updating source")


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
        return autosync.sync(db, s)
    except source_sync.HostNotAllowed as e:
        raise HTTPException(400, str(e))
    except source_sync.SyncError as e:
        raise HTTPException(502, str(e))


@router.post("/sources/github/preview")
def github_preview(body: schemas.GithubPreviewIn):
    try:
        return github.preview(body.url, body.asset_pattern.strip() or "*.ipa", body.include_prereleases)
    except (github.BadRepo, source_sync.HostNotAllowed) as e:
        raise HTTPException(400, str(e))
    except github.RepoNotFound as e:
        raise HTTPException(404, str(e))
    except source_sync.SyncError as e:
        raise HTTPException(502, str(e))


def _feeds(db) -> dict[int, int]:
    """app id -> the GitHub source linked to it, which may not have a version of it yet."""
    return dict(db.execute(select(m.Source.app_id, m.Source.id).where(m.Source.app_id.is_not(None))).all())


@router.get("/apps")
def list_apps(db: Session = Depends(get_db)):
    by_app: dict[int, list] = {}
    for v in db.scalars(select(m.AppVersion)):
        by_app.setdefault(v.app_id, []).append(v)
    apps = db.scalars(select(m.App).where(m.App.id.in_(list(by_app)))).all() if by_app else []
    apps = sorted(apps, key=lambda a: ((a.name or a.bundle_id).lower(), a.id))
    counts, feeds = installs.counts(db), _feeds(db)
    return [schemas.admin_app_out(a, vsort.newest_first(by_app[a.id]), counts.get(a.id), feeds.get(a.id)) for a in apps]


@router.get("/apps/{app_id}/installs")
def app_installs(app_id: int, db: Session = Depends(get_db)):
    if db.get(m.App, app_id) is None:
        raise HTTPException(404, "app not found")
    return (installs.counts(db).get(app_id) or {"devices": 0, "synced": 0}) | {"on": installs.synced_devices(db, app_id)}


@router.patch("/apps/{app_id}")
def update_app(app_id: int, body: schemas.AppPatch, admin: m.User = Depends(require_admin),
               db: Session = Depends(get_db)):
    a = db.get(m.App, app_id)
    if a is None:
        raise HTTPException(404, "app not found")
    if "replaces_app" in body.model_fields_set:
        val = (body.replaces_app or "").strip()
        if len(val) > 100:
            raise HTTPException(400, "replaces_app is at most 100 characters")
        a.replaces_app = val or None
    if "category" in body.model_fields_set:
        if body.category is not None and body.category not in schemas.CATEGORIES:
            raise HTTPException(400, "category must be one of " + ", ".join(schemas.CATEGORIES))
        a.category = body.category
    if "signing_bundle_id" in body.model_fields_set:
        val = (body.signing_bundle_id or "").strip()
        if val.lower() == a.bundle_id.lower():
            val = ""
        if val and (len(val) > schemas.MAX_BUNDLE_ID or not schemas.BUNDLE_ID_RE.fullmatch(val)):
            raise HTTPException(400, "signing_bundle_id must be a reverse-DNS bundle ID such as com.example.app "
                                     f"(letters, digits, '-' and '.', at most {schemas.MAX_BUNDLE_ID} characters)")
        low = val.lower()
        if val and db.scalar(select(m.App.id).where(m.App.id != a.id, (func.lower(m.App.bundle_id) == low)
                                                    | (func.lower(m.App.signing_bundle_id) == low))):
            raise HTTPException(409, "another app already uses this bundle ID")
        changed = (a.signing_bundle_id or None) != (val or None)
        a.signing_bundle_id = val or None
        if changed:  # the next sign uses it; resign_needed tells the admin until then
            audit.record(db, admin, "app.signing_bundle_id", str(a.id), val or "(cleared)")
    db.commit()
    return schemas.admin_app_out(a, vsort.newest_first(list(a.versions)), installs.counts(db).get(a.id), _feeds(db).get(a.id))


@router.get("/apps/{app_id}/icon")
def admin_icon(app_id: int, db: Session = Depends(get_db)):
    from fastapi.responses import FileResponse
    if db.get(m.App, app_id) is None or (c := icons.cached(app_id)) is None:
        raise HTTPException(404, "no icon")
    path, media = c
    return FileResponse(path, media_type=media, headers={
        "Content-Security-Policy": "default-src 'none'; sandbox", "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, max-age=300"})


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
    publishing.publish(db, v)
    audit.record(db, admin, "version.publish", str(v.id))
    return schemas.version_out(v)


@router.post("/versions/{version_id}/unpublish")
def unpublish(version_id: int, admin: m.User = Depends(require_admin), db: Session = Depends(get_db)):
    v = db.get(m.AppVersion, version_id)
    if v is None:
        raise HTTPException(404, "version not found")
    if v.status not in ("published", "superseded"):
        raise HTTPException(409, "only published versions can be unpublished")
    # a re-sign of everything signs published versions too, and would put the file back
    if db.scalar(select(m.SignJob.id).where(m.SignJob.status.in_(("queued", "running")),
                                            (m.SignJob.target_version_id == v.id) | (m.SignJob.kind == "resign_all")).limit(1)):
        raise HTTPException(409, "a job is signing it; try again when it has finished")
    was = v.status
    publishing.unpublish(db, v)
    audit.record(db, admin, "version.unpublish", str(v.id), f"{v.app.name or v.app.bundle_id} {v.version}, was {was}")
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
                     status="new", size=size, sha256=sha, uploaded=True)
    db.add(v)
    db.commit()
    icons.from_ipa(db, app.id, final)
    audit.record(db, admin, "app.upload", str(v.id), info["bundle_id"])
    return schemas.version_out(v)

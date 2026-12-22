import json
import logging
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from sqlalchemy import select
from starlette.middleware.sessions import SessionMiddleware
from .config import settings
from .db import init_db, SessionLocal
from . import models as m
from .routes import (auth_routes, register, user_api, install, admin_devices, admin_sources,
                     admin_sign, admin_apple, admin_signing, admin_users, admin_audit, feedback, mdm as mdm_routes, metrics)
from .services import autosync, ios_builds, jobs, mdm, signing_health, source_sync
from .services.ratelimit import RateLimitMiddleware

log = logging.getLogger("ipa_store")


def seed_sources():
    path = settings.sources_config
    if not path:
        return
    try:
        with open(path) as f:
            items = json.load(f)
    except (OSError, ValueError) as e:
        log.warning("cannot read SOURCES_CONFIG %s: %s", path, e)
        return
    db = SessionLocal()
    try:
        for it in items if isinstance(items, list) else []:
            try:
                name, url = str(it["name"]), str(it["url"])
                kind = str(it.get("kind") or "altstore")
                if kind == "github":
                    from .services import github
                    url = github.canonical_url(*github.parse_repo(url))
                    github.check_hosts()
                elif kind == "altstore":
                    source_sync.check_url(url)
                else:
                    raise ValueError(f"unknown kind {kind}")
            except (KeyError, TypeError, ValueError, AttributeError, source_sync.HostNotAllowed) as e:
                log.warning("skipping source %r: %s", it, e)
                continue
            if not db.scalar(select(m.Source).where(m.Source.url == url)):
                s = m.Source(name=name, url=url, kind=kind)
                if kind == "github":
                    s.asset_pattern = str(it.get("asset_pattern") or "*.ipa")[:255]
                    s.include_prereleases = bool(it.get("include_prereleases"))
                s.auto_sign = bool(it.get("auto_sign"))
                s.auto_publish = s.auto_sign and bool(it.get("auto_publish"))
                db.add(s)
        db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    os.makedirs(os.path.join(settings.storage_dir, "raw"), exist_ok=True)
    os.makedirs(os.path.join(settings.storage_dir, "signed"), exist_ok=True)
    jobs.recover_stuck()
    seed_sources()
    ios_builds.start_scheduler()
    autosync.start_scheduler()
    signing_health.start_scheduler()
    mdm.start_scheduler()
    if settings.allow_dev_login:
        log.warning("ALLOW_DEV_LOGIN=1: /auth/dev-login is ENABLED. Never use this in production.")
    yield
    autosync.stop_scheduler()
    ios_builds.stop_scheduler()
    signing_health.stop_scheduler()
    mdm.stop_scheduler()


def create_app() -> FastAPI:
    if not settings.session_secret:
        raise RuntimeError("SESSION_SECRET is required")
    app = FastAPI(title="IPA Store", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(SessionMiddleware, secret_key=settings.session_secret, same_site="lax",
                       https_only=settings.https_only, max_age=settings.session_max_age)
    app.add_middleware(RateLimitMiddleware)  # outermost: refused requests never reach the session or a route

    @app.get("/healthz")
    def healthz():
        return {"ok": True, "version": settings.app_version}

    for r in (auth_routes.router, auth_routes.api_router, register.router, user_api.router,
              install.router, admin_devices.router, admin_sources.router, admin_sign.router, admin_apple.router, admin_signing.router, admin_users.router,
              admin_audit.router,
              mdm_routes.router, feedback.router, feedback.admin_router, metrics.router):
        app.include_router(r)
    return app


app = create_app()

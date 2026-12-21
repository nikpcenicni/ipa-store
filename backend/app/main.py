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
                     admin_sign, admin_apple, metrics)
from .services import jobs, source_sync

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
                source_sync.check_url(url)
            except (KeyError, TypeError, source_sync.HostNotAllowed) as e:
                log.warning("skipping source %r: %s", it, e)
                continue
            if not db.scalar(select(m.Source).where(m.Source.url == url)):
                db.add(m.Source(name=name, url=url))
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
    if settings.allow_dev_login:
        log.warning("ALLOW_DEV_LOGIN=1: /auth/dev-login is ENABLED. Never use this in production.")
    yield


def create_app() -> FastAPI:
    if not settings.session_secret:
        raise RuntimeError("SESSION_SECRET is required")
    app = FastAPI(title="IPA Store", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(SessionMiddleware, secret_key=settings.session_secret, same_site="lax",
                       https_only=settings.https_only, max_age=settings.session_max_age)

    @app.get("/healthz")
    def healthz():
        return {"ok": True, "version": settings.app_version}

    for r in (auth_routes.router, auth_routes.api_router, register.router, user_api.router,
              install.router, admin_devices.router, admin_sources.router, admin_sign.router, admin_apple.router,
              metrics.router):
        app.include_router(r)
    return app


app = create_app()

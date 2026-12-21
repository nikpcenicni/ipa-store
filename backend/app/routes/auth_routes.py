import logging
from urllib.parse import urlencode
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from .. import auth
from ..config import settings
from ..db import get_db
from ..deps import require_user, api_deps
from .. import models as m
from ..services import device_links

log = logging.getLogger(__name__)
router = APIRouter()
api_router = APIRouter(prefix="/api", dependencies=api_deps)


@router.get("/auth/login")
async def login(request: Request, next: str | None = None):
    if not auth.oidc_configured():
        raise HTTPException(503, "OIDC is not configured")
    request.session["next"] = auth.safe_next(next)
    return await auth.get_client().authorize_redirect(request, f"{settings.base_url}/auth/callback")


@router.get("/auth/callback")
async def callback(request: Request, db: Session = Depends(get_db)):
    if not auth.oidc_configured():
        raise HTTPException(503, "OIDC is not configured")
    client = auth.get_client()
    try:
        token = await client.authorize_access_token(request)
    except Exception as e:  # noqa: BLE001
        log.warning("OIDC callback failed: %s", e)
        raise HTTPException(400, "login failed")
    claims = dict(token.get("userinfo") or {})
    try:
        extra = await client.userinfo(token=token)
        claims = {**claims, **dict(extra)}
    except Exception:  # noqa: BLE001
        pass
    sub = claims.get("sub")
    if not sub:
        raise HTTPException(400, "no sub claim")
    user = auth.upsert_user(db, sub, claims.get("email", ""),
                            claims.get("name") or claims.get("preferred_username") or "",
                            auth.claim_is_admin(claims))
    device_links.apply_claims(db, user)
    nxt = auth.safe_next(request.session.get("next"))
    request.session.clear()
    request.session["uid"] = user.id
    return RedirectResponse(nxt, status_code=302)


@router.get("/auth/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/", status_code=302)


@router.get("/auth/dev-login")
def dev_login(request: Request, email: str = "dev@example.com", admin: int = 0,
              next: str | None = None, db: Session = Depends(get_db)):
    if not settings.allow_dev_login:
        raise HTTPException(404, "not found")
    log.warning("DEV LOGIN used for %s (admin=%s) — ALLOW_DEV_LOGIN must never be set in production", email, admin)
    user = auth.upsert_user(db, f"dev:{email}", email, email.split("@")[0], bool(admin))
    device_links.apply_claims(db, user)
    request.session.clear()
    request.session["uid"] = user.id
    return RedirectResponse(auth.safe_next(next), status_code=302)


@api_router.get("/me")
def me(user: m.User = Depends(require_user)):
    return {"id": user.id, "email": user.email, "name": user.name, "is_admin": user.is_admin}

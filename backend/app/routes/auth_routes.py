import logging
import re
import secrets
from urllib.parse import urlencode
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session
from .. import auth
from ..config import settings
from ..db import get_db
from ..deps import require_user, api_deps, csrf_guard, start_session
from .. import models as m
from ..services import app_tokens, device_links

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
    app_login = _pop_app_login(request)
    try:
        token = await client.authorize_access_token(request)
    except Exception as e:  # noqa: BLE001
        log.warning("OIDC callback failed: %s", e)
        if app_login:
            return _to_app(error="login_failed", state=app_login["state"])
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
    user = auth.upsert_user(db, sub, auth.trusted_email(claims),
                            claims.get("name") or claims.get("preferred_username") or "",
                            auth.claim_is_admin(claims))
    device_links.apply_claims(db, user)
    if app_login:
        return _to_app(code=app_tokens.issue_code(db, user, app_login["challenge"]), state=app_login["state"])
    nxt = auth.safe_next(request.session.get("next"))
    start_session(request, user)
    auth.remember_login(request.session, token)
    return RedirectResponse(nxt, status_code=302)


@router.post("/auth/logout", dependencies=[Depends(csrf_guard)])
async def logout(request: Request):
    # POST + CSRF header, so another site cannot log users out with a link or image
    was_oidc = request.session.get("oidc") == 1 and "uid" in request.session
    idt = request.session.get("idt")
    request.session.clear()
    return {"redirect": await auth.end_session_url(was_oidc, idt if isinstance(idt, str) else None)}


def _dev_user(db, email: str, admin: int) -> m.User:
    log.warning("DEV LOGIN used for %s (admin=%s) — ALLOW_DEV_LOGIN must never be set in production", email, admin)
    user = auth.upsert_user(db, f"dev:{email}", email, email.split("@")[0], bool(admin))
    device_links.apply_claims(db, user)
    return user


@router.get("/auth/dev-login")
def dev_login(request: Request, email: str = "dev@example.com", admin: int = 0,
              next: str | None = None, db: Session = Depends(get_db)):
    if not settings.allow_dev_login:
        raise HTTPException(404, "not found")
    user = _dev_user(db, email, admin)
    start_session(request, user)
    return RedirectResponse(auth.safe_next(next), status_code=302)


# --- App sign-in (docs/api-contract.md › App sign-in) ---

APP_CALLBACK = "ipa-store://auth"  # the app's URL scheme; fixed, so a code can never be sent anywhere else
CHALLENGE_RE = re.compile(r"[A-Za-z0-9_-]{43}")
STATE_RE = re.compile(r"[A-Za-z0-9_-]{16,128}")


class AppTokenIn(BaseModel):
    code: str
    code_verifier: str
    device_model: str | None = None  # apps before 0.6 don't send it


MODEL_RE = re.compile(r"[A-Za-z0-9,]{1,32}")  # "iPhone18,1"


def _to_app(**params) -> RedirectResponse:
    return RedirectResponse(f"{APP_CALLBACK}?{urlencode(params)}", status_code=302,
                            headers={"Cache-Control": "no-store"})


def _pop_app_login(request: Request) -> dict | None:
    """The app login this callback finishes, if any. Bound to the OAuth state, so a web login running in the same
    browser at the same time is not mistaken for it."""
    pending = request.session.get("app_login")
    if not isinstance(pending, dict) or pending.get("oauth_state") != request.query_params.get("state"):
        return None
    del request.session["app_login"]
    return pending


@router.get("/auth/app/config")
def app_config():
    return {"login": auth.oidc_configured() or settings.allow_dev_login}


@router.get("/auth/app/login")
async def app_login(request: Request, code_challenge: str = "", state: str = "", email: str = "dev@example.com",
                    admin: int = 0, db: Session = Depends(get_db)):
    if not CHALLENGE_RE.fullmatch(code_challenge) or not STATE_RE.fullmatch(state):
        raise HTTPException(400, "invalid code_challenge or state")
    if not auth.oidc_configured():
        if not settings.allow_dev_login:
            raise HTTPException(503, "OIDC is not configured")
        user = _dev_user(db, email, admin)
        return _to_app(code=app_tokens.issue_code(db, user, code_challenge), state=state)
    oauth_state = secrets.token_urlsafe(24)
    request.session["app_login"] = {"oauth_state": oauth_state, "challenge": code_challenge, "state": state}
    return await auth.get_client().authorize_redirect(request, f"{settings.base_url}/auth/callback", state=oauth_state)


@router.post("/auth/app/token")
def app_token(body: AppTokenIn, response: Response, db: Session = Depends(get_db)):
    model = body.device_model if MODEL_RE.fullmatch(body.device_model or "") else None  # only informs, so never refuse
    issued = app_tokens.redeem_code(db, body.code, body.code_verifier, model)
    if issued is None:
        raise HTTPException(400, "invalid or expired code")
    response.headers["Cache-Control"] = "no-store"
    return issued


@router.post("/auth/app/logout", status_code=204, dependencies=[Depends(csrf_guard)])
def app_logout(request: Request, db: Session = Depends(get_db)):
    app_tokens.revoke(db, app_tokens.bearer(request.headers.get("authorization")))


@api_router.get("/me")
def me(user: m.User = Depends(require_user)):
    return {"id": user.id, "email": user.email, "name": user.name, "is_admin": user.is_admin}

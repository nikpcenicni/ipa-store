import logging
from urllib.parse import urlencode, urlsplit
from authlib.integrations.starlette_client import OAuth
from .config import settings
from . import models as m

log = logging.getLogger(__name__)
_oauth = None
_oauth_key = None


def safe_next(value: str | None, default: str = "/apps") -> str:
    """Only relative same-site paths are allowed (open-redirect guard)."""
    if not value or not value.startswith("/") or value.startswith("//") or "\\" in value \
            or any(ord(c) < 32 for c in value):
        return default
    return value


def oidc_configured() -> bool:
    return bool(settings.oidc_issuer and settings.oidc_client_id)


def get_client():
    global _oauth, _oauth_key
    key = (settings.oidc_issuer, settings.oidc_client_id, settings.oidc_client_secret, settings.oidc_scopes)
    if _oauth is None or _oauth_key != key:
        _oauth = OAuth()
        _oauth.register(
            name="oidc", client_id=settings.oidc_client_id, client_secret=settings.oidc_client_secret,
            server_metadata_url=f"{settings.oidc_issuer}/.well-known/openid-configuration",
            client_kwargs={"scope": settings.oidc_scopes, "code_challenge_method": "S256"})
        _oauth_key = key
    return _oauth.oidc


def claim_is_admin(claims: dict) -> bool:
    v = claims.get(settings.oidc_role_claim)
    if isinstance(v, str):
        v = [v]
    return isinstance(v, (list, tuple)) and settings.oidc_admin_value in v


def trusted_email(claims: dict) -> str:
    """The email to store, or "" when it is not verified. Emails link devices to accounts (claims, assignment),
    so one the user could set freely must not count."""
    email = claims.get("email")
    if not isinstance(email, str) or not email:
        return ""
    if not settings.oidc_require_email_verified:
        return email
    verified = claims.get("email_verified")
    if verified is True or (isinstance(verified, str) and verified.lower() == "true"):
        return email
    log.warning("ignoring unverified email for sub %s (set OIDC_REQUIRE_EMAIL_VERIFIED=0 to trust it)",
                claims.get("sub"))
    return ""


def upsert_user(db, sub: str, email: str, name: str, is_admin: bool) -> m.User:
    from sqlalchemy import select
    user = db.scalar(select(m.User).where(m.User.sub == sub))
    if user is None:
        user = m.User(sub=sub)
        db.add(user)
    user.email, user.name, user.is_admin = email or "", name or "", is_admin
    user.last_login_at = m.utcnow()
    db.commit()
    return user


MAX_ID_TOKEN_IN_SESSION = 1500  # the whole signed cookie must stay under the browsers' 4 KB limit


def remember_login(session, token: dict):
    """After start_session: note an OIDC login and keep a small id_token for id_token_hint at logout."""
    session["oidc"] = 1
    idt = token.get("id_token")
    if isinstance(idt, str) and 0 < len(idt) <= MAX_ID_TOKEN_IN_SESSION:
        session["idt"] = idt


def _safe_endpoint(url) -> str | None:
    """The discovered end_session_endpoint when it is an absolute https URL (http only for an http issuer)."""
    if not isinstance(url, str) or any(ord(c) < 33 for c in url):
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    allowed = {"https"} | ({"http"} if settings.oidc_issuer.startswith("http://") else set())
    if parts.scheme not in allowed or not parts.netloc or parts.fragment:
        return None
    return url


async def end_session_url(was_oidc: bool, id_token: str | None) -> str | None:
    """Where the browser goes to end the IdP session (RP-initiated logout), or None."""
    if not (settings.oidc_rp_logout and was_oidc and oidc_configured()):
        return None
    try:
        meta = await get_client().load_server_metadata()
    except Exception as e:  # noqa: BLE001 - logout must still succeed
        log.warning("OIDC discovery failed at logout, IdP session not ended: %s", e)
        return None
    endpoint = _safe_endpoint(meta.get("end_session_endpoint"))
    if endpoint is None:
        return None
    params = {"post_logout_redirect_uri": f"{settings.base_url}/", "client_id": settings.oidc_client_id}
    if id_token:
        params["id_token_hint"] = id_token
    return endpoint + ("&" if urlsplit(endpoint).query else "?") + urlencode(params)

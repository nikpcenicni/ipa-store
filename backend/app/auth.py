import logging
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

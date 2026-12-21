import base64
import hashlib
import hmac
import time
from ..config import settings


def _sig(payload: str) -> str:
    mac = hmac.new(settings.session_secret.encode(), payload.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).decode().rstrip("=")


def make_token(app_id: int, version_id: int, ttl: int | None = None) -> tuple[str, int]:
    exp = int(time.time()) + (ttl if ttl is not None else settings.install_token_ttl)
    payload = f"{app_id}.{version_id}.{exp}"
    return f"{payload}.{_sig(payload)}", exp


def verify_token(token: str | None) -> tuple[int, int] | None:
    """Return (app_id, version_id) if token is valid and unexpired."""
    if not token:
        return None
    try:
        a, v, e, sig = token.split(".")
        payload = f"{a}.{v}.{e}"
        if not hmac.compare_digest(sig, _sig(payload)):
            return None
        if int(e) < time.time():
            return None
        return int(a), int(v)
    except (ValueError, TypeError):
        return None

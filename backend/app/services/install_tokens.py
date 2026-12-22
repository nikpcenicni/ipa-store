import base64
import hashlib
import hmac
import secrets
import time
from typing import NamedTuple
from ..config import settings


def _key() -> bytes:
    """A key of its own derived from SESSION_SECRET, so nothing signed for the session cookie can pass as a token."""
    return hmac.new(settings.session_secret.encode(), b"ipa-store install-token v1", hashlib.sha256).digest()


def _sig(payload: str) -> str:
    mac = hmac.new(_key(), payload.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).decode().rstrip("=")


class InstallToken(NamedTuple):
    app_id: int
    version_id: int
    user_id: int
    device_id: int  # 0 when the link was made without one


# The nonce makes every link unique: installs.py tells apart devices by the link they opened.
def make_token(app_id: int, version_id: int, user_id: int, device_id: int = 0, ttl: int | None = None) -> tuple[str, int]:
    exp = int(time.time()) + (ttl if ttl is not None else settings.install_token_ttl)
    payload = f"{app_id}.{version_id}.{exp}.{user_id}.{device_id}.{secrets.token_urlsafe(8)}"
    return f"{payload}.{_sig(payload)}", exp


def verify_token(token: str | None) -> InstallToken | None:
    """What the token was made for, if it is valid and unexpired."""
    if not token:
        return None
    try:
        a, v, e, u, d, nonce, sig = token.split(".")
        payload = f"{a}.{v}.{e}.{u}.{d}.{nonce}"
        if not hmac.compare_digest(sig, _sig(payload)):
            return None
        if int(e) < time.time():
            return None
        return InstallToken(int(a), int(v), int(u), int(d))
    except (ValueError, TypeError):
        return None

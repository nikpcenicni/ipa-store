"""Wakes a device through Apple's push service, so that it asks the store what to do (docs/api-contract.md › App sync).

The one module that may read the MDM push certificate and key (AGENTS.md, hard rule 4). Never log or return either."""
import logging
import os
import re
import ssl
import threading
import httpx
from cryptography import x509
from cryptography.x509.oid import NameOID
from ..config import settings

log = logging.getLogger(__name__)
APNS = "https://api.push.apple.com"
_TOPIC = re.compile(r"com\.apple\.mgmt\.[A-Za-z0-9.-]{1,200}")
_lock = threading.Lock()
_client: httpx.Client | None = None
_client_for = None


class PushError(RuntimeError):
    pass


class Unregistered(PushError):
    """Apple no longer knows the device under this token: the profile was removed."""


def _stamp():
    try:
        return tuple((p, os.stat(p).st_mtime_ns, os.stat(p).st_size) for p in (settings.mdm_push_cert_path, settings.mdm_push_key_path))
    except OSError as e:
        raise PushError("the MDM push certificate or its key is missing") from e


def topic() -> str:
    """The push topic Apple put in the certificate; it also goes in the profile."""
    _stamp()
    try:
        with open(settings.mdm_push_cert_path, "rb") as f:
            cert = x509.load_pem_x509_certificate(f.read())
        found = cert.subject.get_attributes_for_oid(NameOID.USER_ID)[0].value
    except (OSError, ValueError, IndexError) as e:
        raise PushError("the MDM push certificate cannot be read") from e
    if not _TOPIC.fullmatch(found):
        raise PushError("this is not an MDM push certificate")
    return found


def _make_client() -> httpx.Client:
    ctx = ssl.create_default_context()
    try:
        ctx.load_cert_chain(settings.mdm_push_cert_path, settings.mdm_push_key_path, password=lambda: b"")
    except (OSError, ssl.SSLError) as e:
        raise PushError("the MDM push certificate and key do not fit together") from e
    return httpx.Client(http2=True, verify=ctx, timeout=20)


def _get_client() -> httpx.Client:
    """One connection, as Apple asks, opened again when the certificate was replaced."""
    global _client, _client_for
    stamp = _stamp()
    with _lock:
        if _client is None or _client_for != stamp:
            if _client is not None:
                _client.close()
            _client, _client_for = _make_client(), stamp
        return _client


def wake(push_token: str, push_magic: str):
    try:
        r = _get_client().post(f"{APNS}/3/device/{push_token}", json={"mdm": push_magic},
                               headers={"apns-topic": topic(), "apns-push-type": "mdm", "apns-priority": "10"})
    except httpx.HTTPError as e:
        if "alert" in str(e).lower():  # TLS alert: Apple looked at the certificate and hung up
            raise PushError("Apple refused the MDM push certificate: it is expired, revoked or not from identity.apple.com") from e
        raise PushError(f"cannot reach Apple's push service: {type(e).__name__}") from e
    if r.status_code == 200:
        return
    try:
        reason = str(r.json().get("reason"))[:60]
    except ValueError:
        reason = ""
    if r.status_code == 410 or reason in ("BadDeviceToken", "Unregistered"):
        raise Unregistered(reason)
    raise PushError(f"Apple's push service answered {r.status_code} {reason}")

"""App icons cached in STORAGE_DIR and served by the store, so browsers never contact source hosts.

A source's iconURL is fetched through the same allowlist, https and redirect checks as IPAs, capped in size,
and kept only when its bytes are a PNG, JPEG, GIF or WebP image (never SVG or HTML). Apps without an iconURL get the
icon from their IPA instead (services/ipa_icon.py), when it is uploaded or downloaded.
"""
import logging
import os
import secrets

import httpx
from sqlalchemy import select

from ..config import settings
from .. import models as m
from . import source_sync

log = logging.getLogger(__name__)
MAX_ICON_BYTES = 1024 * 1024
TYPES = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}


def icon_dir() -> str:
    return os.path.join(settings.storage_dir, "icons")


def sniff(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def cached(app_id: int) -> tuple[str, str] | None:
    """(path, media type) of the cached icon, or None."""
    for ext, mt in TYPES.items():
        p = os.path.join(icon_dir(), f"{int(app_id)}.{ext}")
        if os.path.exists(p):
            return p, mt
    return None


def public_url(app_id: int) -> str | None:
    return f"/api/apps/{int(app_id)}/icon" if cached(app_id) else None


def drop(app_id: int):
    for ext in TYPES:
        try:
            os.unlink(os.path.join(icon_dir(), f"{int(app_id)}.{ext}"))
        except FileNotFoundError:
            pass


def fetch(client: httpx.Client, app_id: int, url: str):
    """Download and store one icon. Raises HostNotAllowed / SyncError / httpx.HTTPError."""
    with source_sync.open_stream(client, url, {"Accept": "image/png,image/jpeg,image/gif,image/webp"}) as r:
        if r.status_code != 200:
            raise source_sync.SyncError(f"icon HTTP {r.status_code}")
        buf = bytearray()
        for chunk in r.iter_bytes(65536):
            buf += chunk
            if len(buf) > MAX_ICON_BYTES:
                raise source_sync.SyncError("icon too large")
    ext = sniff(bytes(buf))
    if ext is None:
        raise source_sync.SyncError("icon is not a PNG, JPEG, GIF or WebP image")
    _store(app_id, bytes(buf), ext)


def _store(app_id: int, buf: bytes, ext: str):
    os.makedirs(icon_dir(), exist_ok=True)
    tmp = os.path.join(icon_dir(), f".{int(app_id)}.{secrets.token_hex(4)}.tmp")
    try:
        with open(tmp, "wb") as f:
            f.write(buf)
        drop(app_id)
        os.replace(tmp, os.path.join(icon_dir(), f"{int(app_id)}.{ext}"))
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def cache_missing(db) -> int:
    """Fetch icons for apps that have an iconURL but no cached file. Failures are logged, never raised."""
    todo = [(a.id, a.icon_url) for a in db.scalars(select(m.App).where(m.App.icon_url != ""))
            if a.icon_url and not cached(a.id)]
    if not todo:
        return 0
    n = 0
    with source_sync.client_factory() as client:
        for app_id, url in todo:
            try:
                fetch(client, app_id, url)
                n += 1
            except (source_sync.HostNotAllowed, source_sync.SyncError, httpx.HTTPError, OSError) as e:
                log.warning("icon for app %s not cached: %s", app_id, e)
    return n


def from_ipa(db, app_id: int, ipa_path: str) -> bool:
    """Cache the icon inside this IPA when the app has no iconURL and no cached icon. Never raises."""
    from . import ipa_icon
    app = db.get(m.App, app_id)
    if app is None or app.icon_url or cached(app_id):
        return False
    try:
        data = ipa_icon.extract(ipa_path)
        if data is None or sniff(data) != "png" or len(data) > MAX_ICON_BYTES:
            return False
        _store(app_id, data, "png")
        return True
    except Exception as e:  # noqa: BLE001 - an icon must never fail an upload or a sign job
        log.warning("icon for app %s not taken from the IPA: %s", app_id, e)
        return False

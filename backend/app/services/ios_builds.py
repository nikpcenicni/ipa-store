"""iOS build number -> version ("22C152" -> "18.2").

The enrollment payload reports the build, not the version. The table bundled in app/data/ios_builds.json is generated
by scripts/update-ios-builds.py. With IOS_BUILDS_URL set, a newer table is downloaded on a schedule (through the source
allowlist) and merged over the bundled one, so new iOS releases are known without a store upgrade.
"""
import functools
import json
import logging
import os
import re
import tempfile
import threading
import httpx
from ..config import settings
from . import source_sync

log = logging.getLogger(__name__)
BUNDLED = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "ios_builds.json")
MAX_BYTES = 1024 * 1024
MAX_ENTRIES = 50_000
BUILD_RE = re.compile(r"^[0-9]{1,3}[A-Z][0-9]{1,5}[a-z]?$")
VERSION_RE = re.compile(r"^[0-9]{1,3}(?:\.[0-9]{1,3}){1,3}$")

_lock = threading.Lock()
_downloaded: dict[str, str] | None = None
_stop = threading.Event()
_thread: threading.Thread | None = None


class TableError(ValueError):
    pass


def downloaded_path() -> str:
    return os.path.join(settings.storage_dir, "ios_builds.json")


def validate(data: bytes) -> dict[str, str]:
    """A JSON object of build -> version, with sane keys and values. Anything else is refused as a whole."""
    try:
        doc = json.loads(data)
    except (ValueError, UnicodeDecodeError) as e:
        raise TableError("not JSON") from e
    if not isinstance(doc, dict) or not doc or len(doc) > MAX_ENTRIES:
        raise TableError("expected a non-empty JSON object")
    for k, v in doc.items():
        if not isinstance(v, str) or not BUILD_RE.match(k) or not VERSION_RE.match(v):
            raise TableError(f"invalid entry {k[:20]!r}")
    return doc


@functools.cache
def _bundled() -> dict[str, str]:
    with open(BUNDLED, "rb") as f:
        return validate(f.read())


def _load_downloaded() -> dict[str, str]:
    global _downloaded
    with _lock:
        if _downloaded is None:
            try:
                with open(downloaded_path(), "rb") as f:
                    _downloaded = validate(f.read(MAX_BYTES + 1))
            except (OSError, TableError):
                _downloaded = {}
        return _downloaded


def version_for(build: str | None) -> str | None:
    build = (build or "").strip()
    if not build:
        return None
    if VERSION_RE.match(build):  # already a version
        return build
    return _load_downloaded().get(build) or _bundled().get(build)


def refresh() -> int:
    """Download IOS_BUILDS_URL, validate it and store it atomically. Returns the number of builds."""
    global _downloaded
    url = settings.ios_builds_url
    if not url:
        return 0
    with source_sync.client_factory() as client, \
            source_sync.open_stream(client, url, {"Accept": "application/json"}) as r:
        if r.status_code != 200:
            raise TableError(f"HTTP {r.status_code}")
        buf = bytearray()
        for chunk in r.iter_bytes(65536):
            buf += chunk
            if len(buf) > MAX_BYTES:
                raise TableError("table too large")
    table = validate(bytes(buf))
    os.makedirs(settings.storage_dir, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=settings.storage_dir, suffix=".part")
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(bytes(buf))
        os.replace(tmp, downloaded_path())
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    with _lock:
        _downloaded = table
    return len(table)


def _loop():
    while not _stop.is_set():
        try:
            n = refresh()
            log.info("iOS build table refreshed: %d builds", n)
        except (source_sync.HostNotAllowed, source_sync.SyncError, TableError, OSError, httpx.HTTPError) as e:
            log.warning("iOS build table refresh failed: %s", e)
        except Exception:  # never let the scheduler die  # noqa: BLE001
            log.exception("iOS build table refresh failed")
        _stop.wait(settings.ios_builds_sync_hours * 3600)


def start_scheduler() -> bool:
    """Start the background refresh when IOS_BUILDS_URL is set. Safe to call more than once."""
    global _thread
    if not settings.ios_builds_url or (_thread is not None and _thread.is_alive()):
        return False
    _stop.clear()
    _thread = threading.Thread(target=_loop, daemon=True, name="ios-builds")
    _thread.start()
    return True


def stop_scheduler():
    _stop.set()

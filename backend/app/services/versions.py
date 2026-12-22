"""Version-number ordering: 2.10.0 sorts above 2.9.3 (see docs/api-contract.md › Version ordering)."""
import re

_SPLIT = re.compile(r"[.\-+_ ]+")


def _key(s: str | None):
    parts = []
    for p in _SPLIT.split((s or "").strip()):
        if not p:
            continue
        # numbers sort above text in the same position, so 1.0 > 1.0-beta's "beta" part never compares int to str
        parts.append((1, int(p), "") if p.isdigit() else (0, 0, p.lower()))
    return tuple(parts)


def _build_key(v):
    """A release that wasn't downloaded yet has no build number. It is taken for newer than the builds of the same
    version that are already here: a source offers it because it is new."""
    if not v.build_version and v.sha256 is None:
        return ((2, 0, ""),)
    return _key(v.build_version)


def sort_key(v):
    """Ascending key for an AppVersion; sort with reverse=True for newest first."""
    return (_key(v.version), _build_key(v), v.id or 0)


def newest_first(versions):
    return sorted(versions, key=sort_key, reverse=True)


def take_over(upload, source_id: int, download_url: str, notes: str | None, released_at):
    """A source offers a version an admin had uploaded: it belongs to the source from now on. Its file, status and
    signature stay, and so does the mark that it was uploaded."""
    upload.uploaded = upload.is_upload
    upload.source_id, upload.download_url = source_id, download_url
    upload.notes, upload.released_at = upload.notes or notes, upload.released_at or released_at

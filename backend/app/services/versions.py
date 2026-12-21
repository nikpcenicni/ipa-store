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


def sort_key(v):
    """Ascending key for an AppVersion; sort with reverse=True for newest first."""
    return (_key(v.version), _key(v.build_version), v.id or 0)


def newest_first(versions):
    return sorted(versions, key=sort_key, reverse=True)

"""Certificate, profile and MDM push certificate expiry, and "profile changed since the published apps were signed".

Never reads the certificate or profile files: expiry dates come from the App Store Connect API (stored by asc.py)
or from the operator, and change detection uses os.stat only.
"""
import logging
import math
import os
import threading
from datetime import datetime, timezone
from sqlalchemy import select
from ..config import settings
from ..db import SessionLocal
from .. import models as m, schemas
from . import asc, notify

log = logging.getLogger(__name__)
DOCS_URL = "https://pcenicni.dev/ipa-store/docs.html?p=operations#yearly-renewals"
PUSH_DOCS_URL = "https://pcenicni.dev/ipa-store/docs.html?p=app-sync#renewing-every-year"
KINDS = {"certificate": "Distribution certificate", "profile": "Ad Hoc provisioning profile",
         "push_certificate": "MDM push certificate"}
COLUMNS = {"certificate": "cert", "profile": "profile", "push_certificate": "push"}  # prefixes in SigningState
CHECK_SECONDS = 24 * 3600

_stop = threading.Event()
_thread: threading.Thread | None = None


def get_state(db) -> m.SigningState:
    st = db.get(m.SigningState, 1)
    if st is None:
        st = m.SigningState(id=1)
        db.add(st)
        db.commit()
    return st


def parse_date(value: str) -> datetime:
    """ISO-8601 date (00:00 UTC) or date-time (UTC unless it has an offset) → naive UTC. ValueError otherwise."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("expected an ISO-8601 date")
    v = value.strip()
    dt = datetime.fromisoformat(v[:-1] + "+00:00" if v.endswith(("Z", "z")) else v)
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    if not 2000 <= dt.year <= 2200:
        raise ValueError("date out of range")
    return dt


# ---------------------------------------------------------------- profile stat

def profile_stat() -> tuple[int, int] | None:
    """(st_mtime_ns, st_size) of the profile the signer uses, or None when it does not exist. os.stat only."""
    try:
        s = os.stat(asc.signing_paths()[1])
    except OSError:
        return None
    return s.st_mtime_ns, s.st_size


def profile_changed(db) -> bool:
    cur = profile_stat()
    if cur is None:
        return False
    rows = db.execute(select(m.AppVersion.signed_profile_mtime_ns, m.AppVersion.signed_profile_size)
                      .where(m.AppVersion.status == "published",
                             m.AppVersion.signed_profile_mtime_ns.is_not(None))).all()
    return any((mt, size) != cur for mt, size in rows)


# ---------------------------------------------------------------- expiry

def _apple_dates(db) -> dict[str, datetime | None]:
    st = db.get(m.AppleState, 1) if settings.asc_enabled else None
    if st is None:
        return {}
    managed_prov = os.path.exists(asc.managed_path(asc.PROFILE_FILE))
    return {"certificate": st.cert_expires_at, "profile": st.profile_expires_at if managed_prov else None}


def _manual_dates(st: m.SigningState | None) -> dict[str, datetime | None]:
    return {} if st is None else {k: getattr(st, f"{c}_manual_expires_at") for k, c in COLUMNS.items()}


def effective(db) -> dict[str, tuple[datetime | None, str | None, datetime | None, datetime | None]]:
    """kind -> (expires_at, source, apple, manual). The push certificate only counts while app sync is on."""
    apple, manual = _apple_dates(db), _manual_dates(db.get(m.SigningState, 1))
    out = {}
    for k in KINDS:
        if k == "push_certificate" and not settings.mdm_enabled:
            continue
        a, mn = apple.get(k), manual.get(k)
        out[k] = (a, "apple", a, mn) if a else (mn, "manual", a, mn) if mn else (None, None, a, mn)
    return out


def days_left(expires: datetime, now: datetime | None = None) -> int:
    now = now or m.utcnow()
    return math.floor((expires - now).total_seconds() / 86400)


def thresholds() -> list[int]:
    """Days-left thresholds that each send one notification, highest first. 0 = expired."""
    w = settings.expiry_warn_days
    return sorted({w, *(t for t in (7, 1) if t <= w)}, reverse=True) + [0]


def level(expires: datetime, now: datetime | None = None) -> int | None:
    """Lowest threshold reached (0 = expired), or None while the date is further away than EXPIRY_WARN_DAYS."""
    now = now or m.utcnow()
    if expires <= now:
        return 0
    d = days_left(expires, now)
    reached = [t for t in thresholds() if t and d <= t]
    return min(reached) if reached else None


def _expiry_out(expires, source, apple, manual, now) -> dict:
    out = {"expires_at": schemas.iso(expires), "source": source, "apple_expires_at": schemas.iso(apple),
           "manual_expires_at": schemas.iso(manual), "days_left": None, "warning": False, "expired": False}
    if expires is not None:
        d = days_left(expires, now)
        out.update(days_left=d, expired=expires <= now, warning=expires <= now or d <= settings.expiry_warn_days)
    return out


def status(db) -> dict:
    now = m.utcnow()
    eff = effective(db)
    last = db.scalar(select(m.SignJob.finished_at).where(m.SignJob.kind == "resign_all",
                                                         m.SignJob.status == "succeeded")
                     .order_by(m.SignJob.finished_at.desc()).limit(1))
    return {
        "warn_days": settings.expiry_warn_days,
        "certificate": _expiry_out(*eff["certificate"], now),
        "profile": _expiry_out(*eff["profile"], now),
        "push_certificate": _expiry_out(*eff["push_certificate"], now) if "push_certificate" in eff else None,
        "profile_present": profile_stat() is not None,
        "profile_changed": profile_changed(db),
        "last_resign_at": schemas.iso(last),
    }


def set_manual(db, fields: dict) -> None:
    """fields: {"certificate_expires_at"?: str|None, "profile_expires_at"?: str|None,
    "push_certificate_expires_at"?: str|None}. Raises ValueError."""
    parsed = {k: (None if v is None else parse_date(v)) for k, v in fields.items()}
    st = get_state(db)
    for kind, column in COLUMNS.items():
        if f"{kind}_expires_at" in parsed:
            setattr(st, f"{column}_manual_expires_at", parsed[f"{kind}_expires_at"])
    db.commit()


# ---------------------------------------------------------------- notifications

def _message(kind: str, expires: datetime, lvl: int, now: datetime) -> tuple[str, str]:
    what = KINDS[kind]
    push = kind == "push_certificate"
    lower = what if push else what.lower()  # "MDM push certificate" keeps its capitals
    when = expires.strftime("%Y-%m-%d %H:%M UTC")
    if lvl == 0:
        title = f"{what} expired"
        body = f"The {lower} expired on {when}. " + (
            "App sync has stopped." if push else "Installs and app launches fail until it is renewed.")
    else:
        d = days_left(expires, now)
        title = f"{what} expires in {d} day{'' if d == 1 else 's'}"
        body = f"The {lower} expires on {when}."
    body += (" Renew it with the same Apple Account, or everyone has to install the app sync profile again, "
             f"and enter the new date: {PUSH_DOCS_URL}" if push else f" Renew it and re-sign all apps: {DOCS_URL}")
    body += f" (status: {settings.base_url}/admin/devices)."
    return title, body


def check(db, now: datetime | None = None) -> list[str]:
    """Send the expiry notifications that are due. Returns the kinds notified (for tests)."""
    now = now or m.utcnow()
    if not notify.enabled():
        return []
    st = get_state(db)
    sent = []
    for kind, (expires, *_rest) in effective(db).items():
        if expires is None:
            continue
        lvl = level(expires, now)
        if lvl is None:
            continue
        prefix = COLUMNS[kind]
        n_for, n_lvl = getattr(st, f"{prefix}_notified_for"), getattr(st, f"{prefix}_notified_level")
        if n_for == expires and n_lvl is not None and n_lvl <= lvl:
            continue
        if notify.send(*_message(kind, expires, lvl, now)):
            setattr(st, f"{prefix}_notified_for", expires)
            setattr(st, f"{prefix}_notified_level", lvl)
            db.commit()
            sent.append(kind)
    return sent


def _loop():
    while not _stop.is_set():
        try:
            db = SessionLocal()
            try:
                check(db)
            finally:
                db.close()
        except Exception:  # never let the scheduler die  # noqa: BLE001
            log.exception("signing expiry check failed")
        _stop.wait(CHECK_SECONDS)


def start_scheduler() -> bool:
    """Start the daily expiry check (also runs once right away). Safe to call more than once."""
    global _thread
    if _thread is not None and _thread.is_alive():
        return False
    _stop.clear()
    _thread = threading.Thread(target=_loop, daemon=True, name="signing-expiry")
    _thread.start()
    return True


def stop_scheduler():
    _stop.set()
    if _thread is not None:
        _thread.join(5)

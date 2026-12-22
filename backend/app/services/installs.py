"""Which version of an app each registered device last got from the store (docs/api-contract.md › Installs)."""
import hashlib
import logging
import re
import threading
from collections import OrderedDict
from datetime import timedelta
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from ..config import settings
from .. import models as m, schemas

log = logging.getLogger(__name__)
_UA_RE = re.compile(r"\bmodel/((?:iPhone|iPad|iPod)\d{1,3},\d{1,3})\b")

# The manifest request may name the model when the IPA download that follows doesn't. In memory: one replica, and a
# lost entry only makes the device harder to tell.
_seen: OrderedDict[str, str] = OrderedDict()
_lock = threading.Lock()
_MAX_SEEN = 1000


def _key(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def model_from(user_agent: str | None) -> str | None:
    found = _UA_RE.search((user_agent or "")[:500])
    return found.group(1) if found else None


def saw_device(token: str, user_agent: str | None):
    if model := model_from(user_agent):
        with _lock:
            _seen[_key(token)] = model
            while len(_seen) > _MAX_SEEN:
                _seen.popitem(last=False)


def _device_for(db, user_id: int, model: str | None) -> m.Device | None:
    """The user's approved device a download came from, only when there is no doubt."""
    devices = db.scalars(select(m.Device).where(m.Device.user_id == user_id, m.Device.status == "approved")).all()
    if model:
        devices = [d for d in devices if d.model == model] or [d for d in devices if not d.model]
    return devices[0] if len(devices) == 1 else None


def _seen_model(token: str) -> str | None:
    with _lock:
        return _seen.get(_key(token))


def device_seen(db, tok, token: str) -> int | None:
    """The user's device that opened this link, once iOS has named its model and that settles it."""
    model = _seen_model(token)
    device = _device_for(db, tok.user_id, model) if model else None
    return device.id if device else None


def delivered(db, tok, version: m.AppVersion, token: str, user_agent: str | None):
    """An IPA is being downloaded. Never fails the download."""
    try:
        saw_device(token, user_agent)
        model = _seen_model(token)
        if tok.device_id:
            device = db.get(m.Device, tok.device_id)
            if device is not None and model and device.model and device.model != model:
                device = None  # the link was opened on another device
        else:
            device = _device_for(db, tok.user_id, model)
        if device is None:
            log.info("install of version %s not recorded: cannot tell which device of user %s it is for",
                     version.id, tok.user_id)
            return
        save(db, device.id, tok.app_id, version)
    except Exception:  # noqa: BLE001
        log.exception("could not record the install of version %s", tok.version_id)
        db.rollback()


def save(db, device_id: int, app_id: int, version: m.AppVersion | None) -> m.Install:
    from . import mdm
    row = _save(db, device_id, app_id, version)
    mdm.sync_soon(db, device_id)
    return row


def _save(db, device_id: int, app_id: int, version: m.AppVersion | None, found: tuple[str, str] | None = None) -> m.Install:
    for attempt in (1, 2):
        row = db.scalar(select(m.Install).where(m.Install.device_id == device_id, m.Install.app_id == app_id))
        if row is None:
            row = m.Install(device_id=device_id, app_id=app_id)
            db.add(row)
        row.version_id = version.id if version else None
        row.signed_at = version.signed_at if version else None
        row.found_version, row.found_build = found or (None, None)
        row.installed_at = m.utcnow()
        try:
            db.commit()
            return row
        except IntegrityError:  # iOS may open several connections for one download
            db.rollback()
            if attempt == 2:
                raise


def remove(db, device_id: int, app_id: int):
    db.execute(delete(m.Install).where(m.Install.device_id == device_id, m.Install.app_id == app_id))
    db.commit()


def out(row: m.Install, version: m.AppVersion | None) -> dict:
    return {"app_id": row.app_id, "version_id": row.version_id, "version": version.version if version else row.found_version,
            "build_version": (version.build_version if version else row.found_build) or None,
            "signed_at": schemas.iso(row.signed_at), "installed_at": schemas.iso(row.installed_at)}


def listed(db, device_id: int) -> list[dict]:
    rows = db.execute(select(m.Install, m.AppVersion).outerjoin(m.AppVersion, m.AppVersion.id == m.Install.version_id)
                      .where(m.Install.device_id == device_id).order_by(m.Install.app_id))
    return [out(i, v) for i, v in rows]


RECENT = timedelta(minutes=30)
RELEASED = ("published", "superseded", "unpublished")  # devices may still have these


def store_apps(db) -> dict[str, int]:
    """bundle id -> app id, for every id an app of the store may be installed under."""
    out = {}
    rows = db.execute(select(m.App.id, m.App.bundle_id, m.AppVersion.signed_bundle_id).join(m.AppVersion, m.AppVersion.app_id == m.App.id)
                      .where(m.AppVersion.status.in_(RELEASED)).order_by(m.App.id))
    for app_id, bundle_id, signed_as in rows:
        out[signed_as or bundle_id] = app_id
    return out


def found_on_device(db, device_id: int, apps: dict[str, dict]) -> bool:
    """App sync's answer: bundle id -> InstalledApplicationListItem, for the store's own apps. Replaces what was assumed.
    True while a download may still be going on, so it is worth asking again soon."""
    known = store_apps(db)
    records = {i.app_id: i for i in db.scalars(select(m.Install).where(m.Install.device_id == device_id))}
    present, unfinished = set(), False
    for bundle_id, item in apps.items():
        app_id = known.get(bundle_id)
        if app_id is None or item.get("AppStoreVendable") is True:
            continue
        present.add(app_id)
        if item.get("Installing") is True:
            unfinished = True  # the download is already on record; its version is known once it is done
            continue
        number, build = (str(item.get(k) or "")[:64] for k in ("ShortVersion", "Version"))
        version = db.scalar(select(m.AppVersion).where(
            m.AppVersion.app_id == app_id, m.AppVersion.version == number, m.AppVersion.build_version == build,
            m.AppVersion.status.in_(RELEASED)))
        old = records.get(app_id)
        if old is not None and version is not None and old.version_id == version.id:
            continue  # keeps when the installed file had been signed, which the device can't tell
        _save(db, device_id, app_id, version, None if version else (number, build))
    for app_id, record in records.items():
        if app_id not in present:
            if m.utcnow() - record.installed_at > RECENT:
                remove(db, device_id, app_id)
            else:
                unfinished = True
    return unfinished


def _synced():
    """Device ids whose apps app sync has read, as a subquery."""
    return select(m.MdmEnrollment.device_id).where(m.MdmEnrollment.last_sync_at.is_not(None), m.MdmEnrollment.push_token.is_not(None))


def counts(db) -> dict[int, dict]:
    """app id -> on how many approved devices it is, and how many of those were read by app sync."""
    base = (select(m.Install.app_id, func.count()).join(m.Device, m.Device.id == m.Install.device_id)
            .where(m.Device.status == "approved").group_by(m.Install.app_id))
    synced = dict(db.execute(base.where(m.Install.device_id.in_(_synced()))).all()) if settings.mdm_enabled else {}
    return {app_id: {"devices": n, "synced": synced.get(app_id, 0)} for app_id, n in db.execute(base)}


def synced_devices(db, app_id: int) -> list[dict]:
    if not settings.mdm_enabled:
        return []
    rows = db.execute(
        select(m.Install, m.Device, m.User, m.AppVersion, m.MdmEnrollment.last_sync_at)
        .join(m.Device, m.Device.id == m.Install.device_id)
        .join(m.MdmEnrollment, m.MdmEnrollment.device_id == m.Device.id)
        .outerjoin(m.User, m.User.id == m.Device.user_id).outerjoin(m.AppVersion, m.AppVersion.id == m.Install.version_id)
        .where(m.Install.app_id == app_id, m.Device.status == "approved", m.Device.id.in_(_synced()))
        .order_by(func.lower(m.Device.name), m.Device.id))
    return [{"device_id": d.id, "device_name": d.name, "model": d.model, "user_name": u.name if u else None,
             "user_email": u.email if u else None, "version": o["version"], "build_version": o["build_version"],
             "is_live": bool(v and v.status == "published"), "last_sync_at": schemas.iso(at)}
            for i, d, u, v, at in rows for o in [out(i, v)]]

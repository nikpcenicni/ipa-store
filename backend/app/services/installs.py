"""Which version of an app each registered device last got from the store (docs/api-contract.md › Installs)."""
import hashlib
import logging
import re
import threading
from collections import OrderedDict
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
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
    for attempt in (1, 2):
        row = db.scalar(select(m.Install).where(m.Install.device_id == device_id, m.Install.app_id == app_id))
        if row is None:
            row = m.Install(device_id=device_id, app_id=app_id)
            db.add(row)
        row.version_id = version.id if version else None
        row.signed_at = version.signed_at if version else None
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
    return {"app_id": row.app_id, "version_id": row.version_id, "version": version.version if version else None,
            "build_version": (version.build_version or None) if version else None,
            "signed_at": schemas.iso(row.signed_at), "installed_at": schemas.iso(row.installed_at)}


def listed(db, device_id: int) -> list[dict]:
    rows = db.execute(select(m.Install, m.AppVersion).outerjoin(m.AppVersion, m.AppVersion.id == m.Install.version_id)
                      .where(m.Install.device_id == device_id).order_by(m.Install.app_id))
    return [out(i, v) for i, v in rows]

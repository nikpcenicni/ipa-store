"""App sync: a minimal MDM server that can only ask which of the store's own apps are installed
(docs/api-contract.md › App sync)."""
import hashlib
import hmac
import logging
import plistlib
import secrets
import threading
import uuid
from datetime import datetime, timedelta, timezone
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID
from sqlalchemy import delete, func, select
from ..config import settings
from ..db import SessionLocal
from .. import models as m
from . import audit, installs, mdm_push

log = logging.getLogger(__name__)
ACCESS_RIGHTS = 256  # inspect installed applications. Never more: iOS refuses to add rights later, and so should we
INSTALL_WITHIN = timedelta(hours=1)
AFTER_DOWNLOAD = timedelta(minutes=2)
MIN_INTERVAL = timedelta(minutes=1)
RETRY = timedelta(hours=1)
TICK = 20


class Refused(Exception):
    """Answer 403: iOS then cancels the installation, or drops the message."""


def _hash(token: str) -> str:
    key = hmac.new(settings.session_secret.encode(), b"ipa-store mdm v1", hashlib.sha256).digest()
    return hmac.new(key, token.encode(), hashlib.sha256).hexdigest()


# ------------------------------------------------------------------ the profile

def _identity() -> tuple[bytes, str]:
    """MDM profiles must contain a device certificate. Nothing here relies on it, so it is made on the spot and its key
    exists only in the profile."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "IPA Store app sync")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=3650)).sign(key, hashes.SHA256()))
    password = secrets.token_urlsafe(16)
    # the older encryption, which every supported iOS can import
    enc = (serialization.PrivateFormat.PKCS12.encryption_builder().kdf_rounds(2048)
           .key_cert_algorithm(pkcs12.PBES.PBESv1SHA1And3KeyTripleDESCBC).hmac_hash(hashes.SHA1()).build(password.encode()))
    return pkcs12.serialize_key_and_certificates(b"ipa-store", key, cert, None, enc), password


def create_profile(db, user: m.User) -> bytes:
    topic = mdm_push.topic()
    token = secrets.token_urlsafe(32)
    db.execute(delete(m.MdmEnrollment).where(m.MdmEnrollment.device_id.is_(None),
                                             m.MdmEnrollment.created_at < m.utcnow() - INSTALL_WITHIN))
    db.add(m.MdmEnrollment(token_hash=_hash(token), user_id=user.id))
    db.commit()
    p12, password = _identity()
    identity = str(uuid.uuid4()).upper()
    base = "app.ipa-store.app-sync"
    return plistlib.dumps({
        "PayloadType": "Configuration", "PayloadVersion": 1, "PayloadIdentifier": base,
        "PayloadUUID": str(uuid.uuid4()).upper(), "PayloadDisplayName": "IPA Store app sync",
        "PayloadOrganization": "IPA Store",
        "PayloadDescription": "Lets your IPA Store and its admins see which versions of its own apps are installed on this device. "
                              "It cannot see other apps, change settings, or lock or erase the device. Remove it at any time.",
        "PayloadContent": [
            {"PayloadType": "com.apple.security.pkcs12", "PayloadVersion": 1, "PayloadIdentifier": f"{base}.identity",
             "PayloadUUID": identity, "PayloadDisplayName": "Device certificate", "PayloadContent": p12, "Password": password},
            {"PayloadType": "com.apple.mdm", "PayloadVersion": 1, "PayloadIdentifier": f"{base}.mdm",
             "PayloadUUID": str(uuid.uuid4()).upper(), "PayloadDisplayName": "App sync",
             "IdentityCertificateUUID": identity, "Topic": topic, "AccessRights": ACCESS_RIGHTS,
             "CheckInURL": f"{settings.base_url}/api/mdm/checkin/{token}",
             "ServerURL": f"{settings.base_url}/api/mdm/server/{token}", "CheckOutWhenRemoved": True},
        ]})


# ------------------------------------------------------------------ messages from the device

def _enrollment(db, token: str, message: dict) -> m.MdmEnrollment:
    e = db.scalar(select(m.MdmEnrollment).where(m.MdmEnrollment.token_hash == _hash(token)))
    if e is None:
        raise Refused("unknown profile")
    udid = str(message.get("UDID") or "").lower()
    if e.device_id is not None:
        device = db.get(m.Device, e.device_id)
        if device is None or device.udid.lower() != udid:
            raise Refused("another device")
    return e


def check_in(db, token: str, message: dict):
    kind = message.get("MessageType")
    e = _enrollment(db, token, message)
    if kind == "Authenticate":
        _authenticate(db, e, str(message.get("UDID") or ""))
    elif e.device_id is None:
        raise Refused("not authenticated yet")
    elif kind == "TokenUpdate":
        push_token, magic = message.get("Token"), message.get("PushMagic")
        if not isinstance(push_token, bytes) or not 16 <= len(push_token) <= 100 or not isinstance(magic, str) or not 0 < len(magic) <= 100:
            raise Refused("malformed token")
        # an UnlockToken may come along; the store must not be able to unlock a device, so it is not kept
        e.push_token, e.push_magic, e.next_sync_at = push_token.hex(), magic, m.utcnow()
        db.commit()
    elif kind == "CheckOut":
        _end(db, e, "the profile was removed")


def _authenticate(db, e: m.MdmEnrollment, udid: str):
    if e.device_id is None and m.utcnow() - e.created_at > INSTALL_WITHIN:
        raise Refused("expired profile")
    device = db.scalar(select(m.Device).where(func.lower(m.Device.udid) == udid.lower(), m.Device.user_id == e.user_id,
                                              m.Device.status == "approved")) if udid else None
    if device is None:
        raise Refused("not an approved device of this account")
    db.execute(delete(m.MdmEnrollment).where(m.MdmEnrollment.device_id == device.id, m.MdmEnrollment.id != e.id))
    e.device_id, e.push_token, e.push_magic, e.command_uuid = device.id, None, None, None
    db.commit()
    audit.record(db, e.user_id, "device.app_sync_on", device.udid)


def _end(db, e: m.MdmEnrollment, why: str):
    device = db.get(m.Device, e.device_id) if e.device_id else None
    user_id = e.user_id
    db.delete(e)
    db.commit()
    if device is not None:
        audit.record(db, user_id, "device.app_sync_off", device.udid, why)


def server(db, token: str, message: dict) -> dict | None:
    """Handles a result and returns the next command, or None for nothing to do."""
    e = _enrollment(db, token, message)
    if e.device_id is None:
        raise Refused("not authenticated yet")
    status = message.get("Status")
    if status == "Idle":
        if e.next_sync_at is not None and e.next_sync_at > m.utcnow() and e.command_uuid is None:
            return None
        return _ask(db, e)
    if status == "NotNow":  # locked: iOS comes back by itself when it can answer
        return None
    if message.get("CommandUUID") != e.command_uuid or e.command_uuid is None:
        return None
    e.command_uuid = None
    if status == "Acknowledged":
        items = message.get("InstalledApplicationList")
        found = {i["Identifier"]: i for i in items if isinstance(i, dict) and isinstance(i.get("Identifier"), str)} \
            if isinstance(items, list) else None
        if found is not None:
            busy = installs.found_on_device(db, e.device_id, found)
            e.last_sync_at = m.utcnow()
            e.next_sync_at = m.utcnow() + (AFTER_DOWNLOAD if busy else timedelta(hours=settings.mdm_sync_hours))
    else:
        log.warning("app sync: device %s answered %s", e.device_id, str(status)[:40])
        e.next_sync_at = m.utcnow() + RETRY
    db.commit()
    return None


def _ask(db, e: m.MdmEnrollment) -> dict | None:
    ids = sorted(installs.store_apps(db))
    if not ids:  # without Identifiers iOS would list every app
        e.next_sync_at = m.utcnow() + timedelta(hours=settings.mdm_sync_hours)
        db.commit()
        return None
    e.command_uuid = str(uuid.uuid4())
    db.commit()
    return {"CommandUUID": e.command_uuid, "Command": {
        "RequestType": "InstalledApplicationList", "Identifiers": ids,
        "Items": ["Identifier", "ShortVersion", "Version", "Installing", "AppStoreVendable"]}}


# ------------------------------------------------------------------ when to ask

def available() -> bool:
    if not settings.mdm_enabled:
        return False
    try:
        mdm_push.topic()
    except mdm_push.PushError:
        return False
    return True


def for_device(db, device_id: int) -> m.MdmEnrollment | None:
    if not settings.mdm_enabled:
        return None
    return db.scalar(select(m.MdmEnrollment).where(m.MdmEnrollment.device_id == device_id, m.MdmEnrollment.push_token.is_not(None)))


def sync_soon(db, device_id: int):
    """After a download started: ask once the app had time to install."""
    e = for_device(db, device_id)
    if e is not None:
        e.next_sync_at = min(e.next_sync_at or datetime.max, m.utcnow() + AFTER_DOWNLOAD)
        db.commit()


def sync_now(db, e: m.MdmEnrollment):
    if e.last_push_at is None or m.utcnow() - e.last_push_at >= MIN_INTERVAL:
        push(db, e)


def push(db, e: m.MdmEnrollment):
    now = m.utcnow()
    e.last_push_at = now
    e.next_sync_at = now + RETRY  # until the device answers
    e.command_uuid = e.command_uuid or "due"  # the next Idle gets the question, whatever next_sync_at says
    db.commit()
    try:
        mdm_push.wake(e.push_token, e.push_magic)
    except mdm_push.Unregistered:
        _end(db, e, "Apple reports the profile as removed")
    except mdm_push.PushError as err:
        log.warning("app sync: %s", err)


def push_due():
    db = SessionLocal()
    try:
        for e in db.scalars(select(m.MdmEnrollment).where(m.MdmEnrollment.push_token.is_not(None),
                                                          m.MdmEnrollment.next_sync_at <= m.utcnow())).all():
            push(db, e)
    finally:
        db.close()


_stop = threading.Event()
_thread: threading.Thread | None = None


def _loop():
    while not _stop.wait(TICK):
        try:
            push_due()
        except Exception:  # noqa: BLE001 - the scheduler must survive
            log.exception("app sync round failed")


def start_scheduler() -> bool:
    global _thread
    if not settings.mdm_enabled or (_thread is not None and _thread.is_alive()):
        return False
    try:
        mdm_push.topic()
    except mdm_push.PushError as e:
        log.warning("MDM_ENABLED=1 but app sync cannot work: %s", e)
    _stop.clear()
    _thread = threading.Thread(target=_loop, daemon=True, name="app-sync")
    _thread.start()
    return True


def stop_scheduler():
    _stop.set()

"""Importing devices registered before the store existed, and linking devices to accounts."""
import csv
import io
import re
from sqlalchemy import select
from .. import models as m
from . import audit

UDID_RE = re.compile(r"^(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{8}-[0-9a-fA-F]{16})$")
MAX_ROWS = 1000


class DeviceFileError(ValueError):
    pass


def norm_email(email: str | None) -> str:
    return (email or "").strip().lower()


def parse_device_file(data: bytes) -> list[tuple[str, str, str]]:
    """Rows of (udid, name, platform) from Apple's tab-separated format or CSV, header optional."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise DeviceFileError("file must be UTF-8 text") from e
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        raise DeviceFileError("file is empty")
    delim = "\t" if "\t" in lines[0] else ","
    rows = []
    for i, cols in enumerate(csv.reader(lines, delimiter=delim)):
        cols = [c.strip() for c in cols]
        if i == 0 and cols and cols[0].lower().replace(" ", "") in ("deviceid", "udid"):
            continue
        if not cols or not cols[0]:
            continue
        rows.append((cols[0], cols[1] if len(cols) > 1 else "", (cols[2] if len(cols) > 2 else "ios").lower()))
        if len(rows) > MAX_ROWS:
            raise DeviceFileError(f"more than {MAX_ROWS} rows")
    return rows


def import_devices(db, actor, rows: list[tuple[str, str, str]], source: str) -> tuple[int, int, list[dict]]:
    """rows: (udid, name, status). Returns (imported, imported_approved, skipped)."""
    existing = {u.lower() for u in db.scalars(select(m.Device.udid))}
    imported = approved = 0
    skipped = []
    for udid, name, status in rows:
        if not UDID_RE.match(udid):
            skipped.append({"udid": udid[:64], "reason": "invalid UDID"})
            continue
        if udid.lower() in existing:
            skipped.append({"udid": udid, "reason": "already in the store"})
            continue
        existing.add(udid.lower())
        db.add(m.Device(udid=udid, name=re.sub(r"[\t\r\n]+", " ", name)[:255], status=status, user_id=None,
                        approved_at=m.utcnow()))
        imported += 1
        approved += status == "approved"
    db.commit()
    if imported:
        audit.record(db, actor, "device.import", source, f"{imported} imported, {len(skipped)} skipped")
    return imported, approved, skipped


def claim_for(db, device_id: int) -> m.DeviceClaim | None:
    return db.scalar(select(m.DeviceClaim).where(m.DeviceClaim.device_id == device_id))


def assign(db, actor, dev: m.Device, email: str | None) -> None:
    """Link to the user with this email now, or store a claim applied at their next login."""
    old = claim_for(db, dev.id)
    if old is not None:
        db.delete(old)
    email = norm_email(email)
    if not email:
        dev.user_id = None
        db.commit()
        audit.record(db, actor, "device.unassign", dev.udid)
        return
    user = db.scalar(select(m.User).where(m.User.email.ilike(email)).order_by(m.User.id))
    if user is not None:
        dev.user_id = user.id
    else:
        dev.user_id = None
        db.add(m.DeviceClaim(device_id=dev.id, email=email, created_by=getattr(actor, "id", actor)))
    db.commit()
    audit.record(db, actor, "device.assign", dev.udid, email + ("" if user else " (claim)"))


def apply_claims(db, user: m.User) -> int:
    """At login: link unowned devices claimed for this user's email."""
    email = norm_email(user.email)
    if not email:
        return 0
    n = 0
    for c in db.scalars(select(m.DeviceClaim).where(m.DeviceClaim.email == email)).all():
        dev = db.get(m.Device, c.device_id)
        if dev is not None and dev.user_id is None:
            dev.user_id = user.id
            n += 1
            audit.record(db, user, "device.link", dev.udid, "claim")
        db.delete(c)
    db.commit()
    return n


def link_on_enroll(db, dev: m.Device, user_id: int) -> str:
    """Ownership decision when an already-known UDID enrolls. Returns the redirect status."""
    if dev.status in ("pending", "rejected"):
        dev.user_id = user_id
        return "pending"
    if dev.user_id == user_id:
        return "already-linked"
    if dev.user_id is None:
        c = claim_for(db, dev.id)
        user = db.get(m.User, user_id)
        if c is None or c.email == norm_email(user.email if user else ""):
            if c is not None:
                db.delete(c)
            dev.user_id = user_id
            return "linked"
    return "owned-by-other"

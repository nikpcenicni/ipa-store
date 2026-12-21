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


def _read_rows(data: bytes) -> list[list[str]]:
    """Non-empty rows of a UTF-8 tab- or comma-separated file, cells stripped, header row left in."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise DeviceFileError("file must be UTF-8 text") from e
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        raise DeviceFileError("file is empty")
    delim = "\t" if "\t" in lines[0] else ","
    rows = [[c.strip() for c in cols] for cols in csv.reader(lines, delimiter=delim)]
    if rows and rows[0] and rows[0][0].lower().replace(" ", "") in ("deviceid", "udid"):
        rows = rows[1:]
    rows = [r for r in rows if r and r[0]]
    if len(rows) > MAX_ROWS:
        raise DeviceFileError(f"more than {MAX_ROWS} rows")
    return rows


def parse_device_file(data: bytes) -> list[tuple[str, str, str]]:
    """Rows of (udid, name, platform) from Apple's tab-separated format or CSV, header optional."""
    return [(c[0], c[1] if len(c) > 1 else "", (c[2] if len(c) > 2 else "ios").lower()) for c in _read_rows(data)]


def parse_assign_file(data: bytes) -> list[tuple[str, str]]:
    """Rows of (udid, email) from a CSV or tab-separated file, header optional."""
    return [(c[0], c[1] if len(c) > 1 else "") for c in _read_rows(data)]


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


def bulk_assign(db, actor, rows: list[tuple[str, str]]) -> tuple[int, int, list[dict]]:
    """rows: (udid, email). Returns (linked now, claims stored, skipped). Never takes a device from another user."""
    by_udid = {d.udid.lower(): d for d in db.scalars(select(m.Device))}
    seen: set[str] = set()
    assigned = claimed = 0
    skipped = []

    def skip(udid, reason):
        skipped.append({"udid": udid[:64], "reason": reason})

    for udid, email in rows:
        email = norm_email(email)
        key = udid.lower()
        if not UDID_RE.match(udid):
            skip(udid, "invalid UDID")
        elif key in seen:
            skip(udid, "duplicate row")
        elif key not in by_udid:
            skip(udid, "not in the store (import it first)")
        elif not email:
            skip(udid, "missing email")
        elif "@" not in email or len(email) > 320:
            skip(udid, "invalid email")
        else:
            dev = by_udid[key]
            owner = db.get(m.User, dev.user_id) if dev.user_id is not None else None
            if owner is not None and norm_email(owner.email) == email:
                skip(udid, "already assigned to this user")
            elif owner is not None:
                skip(udid, "belongs to another user")
            else:
                assign(db, actor, dev, email)
                if dev.user_id is not None:
                    assigned += 1
                else:
                    claimed += 1
        seen.add(key)
    return assigned, claimed, skipped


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

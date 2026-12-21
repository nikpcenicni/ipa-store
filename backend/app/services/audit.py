"""Audit log: writing entries and querying them (docs/api-contract.md › Audit log).

Entries hold ids, UDIDs, emails, names, URLs and counts. Never pass a token, password, key, certificate or profile."""
import csv
import io
from datetime import date, datetime, time, timedelta, timezone
from urllib.parse import urlsplit, urlunsplit
from sqlalchemy import func, or_, select
from .. import models as m


def record(db, actor, action: str, target: str | None = None, detail: str | None = None):
    db.add(m.AuditLog(actor_user_id=getattr(actor, "id", actor), action=action,
                      target=target, detail=detail))
    db.commit()


def safe_url(url: str) -> str:
    """A URL without user info, query or fragment, where credentials or tokens could hide."""
    try:
        p = urlsplit(url)
        host = p.hostname or ""
        if p.port:
            host = f"{host}:{p.port}"
    except ValueError:
        return ""
    return urlunsplit((p.scheme, host, p.path, "", ""))


class BadFilter(ValueError):
    pass


def parse_when(value: str, end: bool = False) -> datetime | None:
    """ISO date or date-time to naive UTC (the column's form). A date-only `end` covers the whole day."""
    value = (value or "").strip()
    if not value:
        return None
    try:
        if len(value) == 10:
            d = date.fromisoformat(value)
            if end:
                return datetime.combine(d + timedelta(days=1), time()) - timedelta(microseconds=1)
            return datetime.combine(d, time())
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise BadFilter(f"invalid date: {value[:40]!r}")
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def query(action: str = "", actor: str = "", q: str = "", since: str = "", until: str = ""):
    """SELECT (AuditLog, actor email, actor name) matching the filters, newest first. Raises BadFilter."""
    lo, hi = parse_when(since), parse_when(until, end=True)
    stmt = (select(m.AuditLog, m.User.email, m.User.name)
            .outerjoin(m.User, m.User.id == m.AuditLog.actor_user_id)
            .order_by(m.AuditLog.id.desc()))
    # autoescape: user input is a literal, never a LIKE pattern
    if action := (action or "").strip():
        stmt = stmt.where(m.AuditLog.action.startswith(action, autoescape=True))
    if actor := (actor or "").strip().lower():
        stmt = stmt.where(func.lower(m.User.email).contains(actor, autoescape=True))
    if q := (q or "").strip().lower():
        stmt = stmt.where(or_(func.lower(m.AuditLog.target).contains(q, autoescape=True),
                              func.lower(m.AuditLog.detail).contains(q, autoescape=True)))
    if lo is not None:
        stmt = stmt.where(m.AuditLog.created_at >= lo)
    if hi is not None:
        stmt = stmt.where(m.AuditLog.created_at <= hi)
    return stmt


def entry_out(row: m.AuditLog, email: str | None, name: str | None) -> dict:
    created = row.created_at.replace(microsecond=0).isoformat() + "Z" if row.created_at else None
    return {"id": row.id, "created_at": created, "actor_user_id": row.actor_user_id,
            "actor_email": email, "actor_name": name, "action": row.action, "target": row.target,
            "detail": row.detail}


CSV_HEADER = ("id", "created_at", "actor_email", "actor_user_id", "action", "target", "detail")
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def csv_cell(v) -> str:
    """OWASP CSV injection: a cell a spreadsheet would read as a formula gets a leading quote."""
    s = "" if v is None else str(v)
    return "'" + s if s.startswith(_FORMULA_START) else s


def csv_line(values) -> str:
    buf = io.StringIO()
    csv.writer(buf, quoting=csv.QUOTE_ALL, lineterminator="\r\n").writerow([csv_cell(v) for v in values])
    return buf.getvalue()


def csv_values(e: dict) -> tuple:
    return tuple(e[k] for k in CSV_HEADER)

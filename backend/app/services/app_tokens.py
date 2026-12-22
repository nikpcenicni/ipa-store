"""Sign-ins of the iPhone/iPad app: one-time login codes and bearer tokens (docs/api-contract.md › App sign-in).

Both are random 32-byte values, stored only as an HMAC keyed from SESSION_SECRET. Never log either."""
import base64
import hashlib
import hmac
import secrets
from datetime import timedelta
from sqlalchemy import delete, func, select, update
from ..config import settings
from .. import models as m

CODE_TTL = 120
MAX_PER_USER = 10
USED_STEP = timedelta(minutes=10)  # how exact last_used_at is, so that not every request writes


def _hash(kind: str, value: str) -> str:
    key = hmac.new(settings.session_secret.encode(), b"ipa-store app-token v1", hashlib.sha256).digest()
    return hmac.new(key, f"{kind}:{value}".encode(), hashlib.sha256).hexdigest()


def _challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def _iso(dt) -> str:
    return dt.replace(microsecond=0).isoformat() + "Z"


def bearer(header: str | None) -> str | None:
    scheme, _, value = (header or "").partition(" ")
    return value.strip() or None if scheme.lower() == "bearer" else None


def issue_code(db, user: m.User, challenge: str) -> str:
    code = secrets.token_urlsafe(32)
    db.execute(delete(m.AppLoginCode).where(m.AppLoginCode.created_at < m.utcnow() - timedelta(seconds=CODE_TTL)))
    db.add(m.AppLoginCode(code_hash=_hash("code", code), user_id=user.id, code_challenge=challenge))
    db.commit()
    return code


def redeem_code(db, code: str, verifier: str, device_model: str | None = None) -> dict | None:
    """AppToken for a valid code and verifier, else None. The code is used up either way."""
    row = db.scalar(select(m.AppLoginCode).where(m.AppLoginCode.code_hash == _hash("code", code)))
    if row is None:
        return None
    user_id, challenge, created = row.user_id, row.code_challenge, row.created_at
    # the DELETE decides who wins when the same code arrives twice at once
    won = db.execute(delete(m.AppLoginCode).where(m.AppLoginCode.id == row.id)).rowcount == 1
    db.commit()
    now = m.utcnow()
    if not won or now - created > timedelta(seconds=CODE_TTL) \
            or not hmac.compare_digest(_challenge(verifier), challenge):
        return None
    token = secrets.token_urlsafe(32)
    db.add(m.AppToken(token_hash=_hash("token", token), user_id=user_id, created_at=now, last_used_at=now,
                      device_model=device_model))
    db.flush()
    db.execute(delete(m.AppToken).where(m.AppToken.created_at <= now - _max_age()))
    keep = select(m.AppToken.id).where(m.AppToken.user_id == user_id).order_by(m.AppToken.id.desc()).limit(MAX_PER_USER)
    db.execute(delete(m.AppToken).where(m.AppToken.user_id == user_id, m.AppToken.id.not_in(keep)))
    db.commit()
    is_admin = db.get(m.User, user_id).is_admin
    return {"token": token, "expires_at": _iso(now + _max_age()),
            "admin_expires_at": _iso(now + min(_max_age(), _admin_age())) if is_admin else None}


def _max_age() -> timedelta:
    return timedelta(seconds=settings.app_token_max_age)


def _admin_age() -> timedelta:
    return timedelta(seconds=settings.session_max_age)


def verify(db, token: str | None) -> m.AppToken | None:
    if not token:
        return None
    row = db.scalar(select(m.AppToken).where(m.AppToken.token_hash == _hash("token", token)))
    now = m.utcnow()
    if row is None or now - row.created_at >= _max_age():
        return None
    if row.last_used_at is None or now - row.last_used_at >= USED_STEP:
        # an UPDATE by id: a sign-in ended at this moment stays ended
        db.execute(update(m.AppToken).where(m.AppToken.id == row.id).values(last_used_at=now))
        db.commit()
    return row


def _live():
    return m.AppToken.created_at > m.utcnow() - _max_age()


def listed(db, user_id: int, current: m.AppToken | None = None) -> list[dict]:
    """The user's sign-ins that still work, newest first."""
    rows = db.scalars(select(m.AppToken).where(m.AppToken.user_id == user_id, _live()).order_by(m.AppToken.id.desc()))
    return [{"id": r.id, "device_model": r.device_model, "created_at": _iso(r.created_at),
             "last_used_at": _iso(r.last_used_at) if r.last_used_at else None,
             "expires_at": _iso(r.created_at + _max_age()), "current": current is not None and r.id == current.id}
            for r in rows]


def counts(db) -> dict[int, int]:
    return dict(db.execute(select(m.AppToken.user_id, func.count()).where(_live()).group_by(m.AppToken.user_id)).all())


def end(db, user_id: int, token_id: int) -> bool:
    found = db.execute(delete(m.AppToken).where(m.AppToken.id == token_id, m.AppToken.user_id == user_id)).rowcount == 1
    db.commit()
    return found


def admin_fresh(row: m.AppToken) -> bool:
    """Admin rights are only re-read at login, so an app has them no longer than a web login does."""
    return m.utcnow() - row.created_at < _admin_age()


def revoke(db, token: str | None):
    if token:
        db.execute(delete(m.AppToken).where(m.AppToken.token_hash == _hash("token", token)))
        db.commit()

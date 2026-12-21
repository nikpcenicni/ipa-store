import time
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session
from .config import settings
from .db import get_db
from . import models as m

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def start_session(request: Request, user: m.User):
    request.session.clear()
    request.session["uid"] = user.id
    request.session["auth_at"] = int(time.time())


def session_user(request: Request, db: Session) -> m.User | None:
    """The logged-in user, or None. Sessions expire SESSION_MAX_AGE after login, however active they are,
    so admin rights and access removed in the IdP take effect (they are only re-read at login)."""
    uid, auth_at = request.session.get("uid"), request.session.get("auth_at")
    if not isinstance(uid, int):
        return None
    if not isinstance(auth_at, int) or not 0 <= time.time() - auth_at < settings.session_max_age:
        request.session.clear()
        return None
    return db.get(m.User, uid)


def require_user(request: Request, db: Session = Depends(get_db)) -> m.User:
    user = session_user(request, db)
    if user is None:
        raise HTTPException(401, "not authenticated")
    return user


def require_admin(user: m.User = Depends(require_user)) -> m.User:
    if not user.is_admin:
        raise HTTPException(403, "admin required")
    return user


def csrf_guard(request: Request):
    if request.method not in SAFE_METHODS and request.headers.get("x-requested-with") != "ipa-store":
        raise HTTPException(403, "missing X-Requested-With header")


api_deps = [Depends(require_user), Depends(csrf_guard)]
admin_deps = [Depends(require_user), Depends(csrf_guard), Depends(require_admin)]

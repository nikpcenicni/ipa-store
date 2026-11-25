from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session
from .db import get_db
from . import models as m

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def require_user(request: Request, db: Session = Depends(get_db)) -> m.User:
    uid = request.session.get("uid")
    user = db.get(m.User, uid) if isinstance(uid, int) else None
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

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from ..db import get_db
from ..deps import admin_deps, require_admin
from .. import models as m, schemas
from ..services import app_tokens, audit

router = APIRouter(prefix="/api/admin", dependencies=admin_deps)


@router.get("/users")
def list_users(db: Session = Depends(get_db)):
    counts: dict[int, dict] = {}
    for uid, status, n in db.execute(select(m.Device.user_id, m.Device.status, func.count())
                                     .where(m.Device.user_id.is_not(None))
                                     .group_by(m.Device.user_id, m.Device.status)):
        counts.setdefault(uid, {})[status] = n
    users = sorted(db.scalars(select(m.User)), key=lambda u: ((u.name or u.email or "").lower(), u.email.lower(), u.id))
    sign_ins = app_tokens.counts(db)
    return [schemas.user_summary_out(u, counts.get(u.id, {}), sign_ins.get(u.id, 0)) for u in users]


def _user(db, user_id: int) -> m.User:
    u = db.get(m.User, user_id)
    if u is None:
        raise HTTPException(404, "user not found")
    return u


@router.get("/users/{user_id}/app-sign-ins")
def app_sign_ins(user_id: int, db: Session = Depends(get_db)):
    return app_tokens.listed(db, _user(db, user_id).id)


@router.delete("/users/{user_id}/app-sign-ins/{sign_in_id}", status_code=204)
def end_app_sign_in(user_id: int, sign_in_id: int, admin: m.User = Depends(require_admin), db: Session = Depends(get_db)):
    u = _user(db, user_id)
    if not app_tokens.end(db, u.id, sign_in_id):
        raise HTTPException(404, "sign-in not found")
    audit.record(db, admin, "user.app_sign_out", u.email, f"sign-in {sign_in_id}")

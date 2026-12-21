from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from ..db import get_db
from ..deps import admin_deps
from .. import models as m, schemas

router = APIRouter(prefix="/api/admin", dependencies=admin_deps)


@router.get("/users")
def list_users(db: Session = Depends(get_db)):
    counts: dict[int, dict] = {}
    for uid, status, n in db.execute(select(m.Device.user_id, m.Device.status, func.count())
                                     .where(m.Device.user_id.is_not(None))
                                     .group_by(m.Device.user_id, m.Device.status)):
        counts.setdefault(uid, {})[status] = n
    users = sorted(db.scalars(select(m.User)), key=lambda u: ((u.name or u.email or "").lower(), u.email.lower(), u.id))
    return [schemas.user_summary_out(u, counts.get(u.id, {})) for u in users]

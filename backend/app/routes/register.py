import logging
import secrets
from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..config import settings
from ..db import get_db
from .. import models as m
from ..services import mobileconfig, udid_parse, notify, audit

log = logging.getLogger(__name__)
router = APIRouter()


@router.get("/register/profile")
def profile(request: Request, db: Session = Depends(get_db)):
    uid = request.session.get("uid")
    user = db.get(m.User, uid) if isinstance(uid, int) else None
    if user is None:
        return RedirectResponse("/auth/login?next=/register", status_code=302)
    tok = secrets.token_urlsafe(32)
    db.add(m.RegistrationToken(token=tok, user_id=user.id,
                               expires_at=m.utcnow() + timedelta(seconds=settings.reg_token_ttl)))
    db.commit()
    return Response(mobileconfig.build_profile(tok), media_type="application/x-apple-aspen-config",
                    headers={"Content-Disposition": 'attachment; filename="register-device.mobileconfig"',
                             "Cache-Control": "no-store"})


@router.post("/register/udid")
async def udid(request: Request, token: str = "", db: Session = Depends(get_db)):
    body = await request.body()
    if len(body) > 256 * 1024:
        raise HTTPException(413, "body too large")
    rt = db.scalar(select(m.RegistrationToken).where(m.RegistrationToken.token == token)) if token else None
    if rt is None or rt.used_at is not None or rt.expires_at < m.utcnow():
        raise HTTPException(400, "invalid or expired registration token")
    try:
        data = udid_parse.parse_udid_body(body)
    except udid_parse.BadUdidBody as e:
        raise HTTPException(400, str(e))
    # consume token only for a well-formed request
    rt.used_at = m.utcnow()
    udid_v = str(data["UDID"])[:64]
    fields = dict(name=str(data.get("DEVICE_NAME") or "")[:255], model=str(data.get("PRODUCT") or "")[:64],
                  os_version=str(data.get("VERSION") or "")[:64], serial=str(data.get("SERIAL") or "")[:64])
    dev = db.scalar(select(m.Device).where(m.Device.udid == udid_v))
    if dev is None:
        dev = m.Device(udid=udid_v, status="pending", user_id=rt.user_id, **fields)
        db.add(dev)
        new = True
    else:
        for k, v in fields.items():
            setattr(dev, k, v)
        if dev.status in ("pending", "rejected"):
            dev.user_id = rt.user_id
        new = False
    db.commit()
    audit.record(db, rt.user_id, "device.register", udid_v, "new" if new else "existing")
    if new:
        notify.send("Device registered", f"{dev.name or dev.udid} ({dev.model}) is pending approval")
    return Response(status_code=301, headers={"Location": f"{settings.base_url}/register?status=pending"})

import asyncio
import hmac
import logging
import secrets
from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from ..config import settings
from ..db import get_db
from ..deps import session_user
from .. import models as m
from ..services import mobileconfig, udid_parse, notify, audit, device_links, enroll_signature

log = logging.getLogger(__name__)
router = APIRouter()


@router.get("/register/profile")
def profile(request: Request, db: Session = Depends(get_db)):
    user = session_user(request, db)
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
    if rt is None or rt.expires_at < m.utcnow():
        raise HTTPException(400, "invalid or expired registration token")
    signed = await asyncio.to_thread(enroll_signature.signed_content, body)
    try:
        # with a valid signature, read only what it covers
        data = udid_parse.parse_udid_body(body if signed is None else signed)
    except udid_parse.BadUdidBody as e:
        raise HTTPException(400, str(e))
    udid_v = str(data["UDID"]).strip()
    if not device_links.UDID_RE.match(udid_v):
        raise HTTPException(400, "invalid UDID")
    # the challenge is this token, so an answer signed for another enrollment does not count
    verified = signed is not None and hmac.compare_digest(str(data.get("CHALLENGE") or "").encode(), token.encode())
    if signed is not None and not verified:
        log.warning("enrollment answer is signed, but for another registration token")
    if settings.enroll_require_signature and not verified:
        raise HTTPException(400, "the answer is not signed by an Apple device")
    if rt.used_at is not None:
        # iOS posts again when the user taps Install a second time. Same device: answer as before.
        if rt.used_udid and rt.used_status and rt.used_udid.lower() == udid_v.lower():
            log.info("registration token reused by the same device; repeating status %s", rt.used_status)
            same = db.scalar(select(m.Device).where(func.lower(m.Device.udid) == udid_v.lower()))
            return _done(rt.used_status, same)
        raise HTTPException(400, "invalid or expired registration token")
    # consume token only for a well-formed request
    rt.used_at = m.utcnow()
    rt.used_udid = udid_v
    fields = dict(name=str(data.get("DEVICE_NAME") or "")[:255], model=str(data.get("PRODUCT") or "")[:64],
                  os_version=str(data.get("VERSION") or "")[:64], serial=str(data.get("SERIAL") or "")[:64])
    # exact, case-insensitive match (never LIKE: user input must not act as a pattern)
    dev = db.scalar(select(m.Device).where(func.lower(m.Device.udid) == udid_v.lower()))
    if dev is None:
        dev = m.Device(udid=udid_v, status="pending", user_id=rt.user_id, udid_verified=verified, **fields)
        db.add(dev)
        outcome, new = "pending", True
    else:
        outcome, new = device_links.link_on_enroll(db, dev, rt.user_id), False
        if outcome != "owned-by-other":  # someone else's device: change nothing
            for k, v in fields.items():
                setattr(dev, k, v)
            dev.udid_verified = verified
    rt.used_status = outcome
    db.commit()
    audit.record(db, rt.user_id, "device.register", udid_v, outcome if verified else f"{outcome}, not verified")
    if new:
        notify.send("Device registered", f"{dev.name or dev.udid} ({dev.model}) is pending approval"
                    + ("" if verified else ". The store could not verify that this device sent it: check the UDID with its owner"))
    elif outcome == "linked":
        audit.record(db, rt.user_id, "device.link", udid_v, "enrollment")
        notify.send("Device linked", f"{dev.name or dev.udid} was linked to an account by enrolling it")
    elif outcome == "owned-by-other":
        notify.send("Device enrollment conflict",
                    f"{dev.name or dev.udid} was enrolled by a different account than its owner or claim; nothing changed")
    return _done(outcome, dev)


def _done(outcome: str, dev: m.Device | None) -> Response:
    # iOS opens this in Safari on the device itself: the one moment the web store can learn which device it is on
    device = f"&device={dev.id}" if dev is not None and outcome != "owned-by-other" else ""
    return Response(status_code=301, headers={"Location": f"{settings.base_url}/register?status={outcome}{device}"})

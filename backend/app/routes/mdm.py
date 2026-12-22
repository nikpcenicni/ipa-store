"""App sync profile and the MDM endpoints iOS calls (docs/api-contract.md › App sync)."""
import logging
import plistlib
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..config import settings
from ..db import get_db
from ..deps import session_user
from .. import models as m
from ..services import mdm, mdm_push

log = logging.getLogger(__name__)
MAX_BODY = 4 * 1024 * 1024


def _enabled():
    if not settings.mdm_enabled:
        raise HTTPException(404, "not found")


router = APIRouter(prefix="/api/mdm", dependencies=[Depends(_enabled)])


@router.get("/profile")
def profile(request: Request, db: Session = Depends(get_db)):
    user = session_user(request, db)
    if user is None:
        return RedirectResponse("/auth/login?next=/register", status_code=302)
    if db.scalar(select(m.Device.id).where(m.Device.user_id == user.id, m.Device.status == "approved").limit(1)) is None:
        raise HTTPException(409, "no approved device")
    try:
        body = mdm.create_profile(db, user)
    except mdm_push.PushError as e:
        log.warning("app sync profile: %s", e)
        raise HTTPException(503, "app sync is not set up correctly; ask an admin")
    return Response(body, media_type="application/x-apple-aspen-config",
                    headers={"Content-Disposition": 'attachment; filename="app-sync.mobileconfig"', "Cache-Control": "no-store"})


async def _message(request: Request) -> dict:
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY:
            raise HTTPException(413, "body too large")
    try:
        message = plistlib.loads(body)
    except Exception:  # noqa: BLE001 - whatever plistlib makes of it
        raise HTTPException(400, "not a property list")
    if not isinstance(message, dict):
        raise HTTPException(400, "not a dictionary")
    return message


async def _handle(work, db, token, message):
    try:
        return await run_in_threadpool(work, db, token, message)
    except mdm.Refused as e:
        log.info("app sync: refused %s: %s", str(message.get("MessageType") or message.get("Status"))[:20], e)
        raise HTTPException(403, "refused")


@router.put("/checkin/{token}")
async def checkin(token: str, request: Request, db: Session = Depends(get_db)):
    await _handle(mdm.check_in, db, token, await _message(request))
    return Response(status_code=200)


@router.put("/server/{token}")
async def server(token: str, request: Request, db: Session = Depends(get_db)):
    command = await _handle(mdm.server, db, token, await _message(request))
    return Response(plistlib.dumps(command) if command else b"", media_type="application/xml")

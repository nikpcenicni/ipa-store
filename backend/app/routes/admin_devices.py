import re
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from fastapi.responses import JSONResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload
from ..db import get_db
from ..deps import admin_deps, require_admin
from .. import models as m, schemas
from ..config import settings
from ..services import asc, audit, device_links, jobs, notify

router = APIRouter(prefix="/api/admin", dependencies=admin_deps)


def _dev(db, device_id: int) -> m.Device:
    d = db.get(m.Device, device_id)
    if d is None:
        raise HTTPException(404, "device not found")
    return d


@router.get("/devices")
def list_devices(db: Session = Depends(get_db)):
    rows = db.scalars(select(m.Device).options(joinedload(m.Device.user)).order_by(m.Device.id)).all()
    claims = {c.device_id: c.email for c in db.scalars(select(m.DeviceClaim))}
    return {"devices": [schemas.device_out(d, with_email=True, claim_email=claims.get(d.id)) for d in rows],
            "quota": schemas.quota(db)}


def _import_result(db, imported: int, approved: int, skipped: list[dict]):
    job_id = jobs.after_device_change(db) if approved else None
    return {"imported": imported, "skipped": skipped, "job_id": job_id, "quota": schemas.quota(db)}


@router.post("/devices/import")
async def import_file(file: UploadFile = File(...), admin: m.User = Depends(require_admin),
                      db: Session = Depends(get_db)):
    data = await file.read(1024 * 1024 + 1)
    if len(data) > 1024 * 1024:
        raise HTTPException(413, "file too large")
    try:
        rows = device_links.parse_device_file(data)
    except device_links.DeviceFileError as e:
        raise HTTPException(400, str(e))
    skipped = [{"udid": u[:64], "reason": f"platform {p!r} is not ios"} for u, _, p in rows if p != "ios"]
    imported, approved, more = device_links.import_devices(
        db, admin, [(u, n, "approved") for u, n, p in rows if p == "ios"], "file")
    return _import_result(db, imported, approved, skipped + more)


@router.post("/devices/import-apple")
def import_apple(admin: m.User = Depends(require_admin), db: Session = Depends(get_db)):
    if not settings.asc_enabled:
        raise HTTPException(409, "App Store Connect automation is disabled")
    try:
        team = asc.team_devices()
    except asc.AscError as e:
        raise HTTPException(502, str(e))
    rows = [(d["udid"], d["name"], "disabled" if d["status"] == "DISABLED" else "approved") for d in team]
    imported, approved, skipped = device_links.import_devices(db, admin, rows, "apple")
    return _import_result(db, imported, approved, skipped)


@router.post("/devices/assign-bulk")
async def assign_bulk(file: UploadFile = File(...), admin: m.User = Depends(require_admin),
                      db: Session = Depends(get_db)):
    data = await file.read(1024 * 1024 + 1)
    if len(data) > 1024 * 1024:
        raise HTTPException(413, "file too large")
    try:
        rows = device_links.parse_assign_file(data)
    except device_links.DeviceFileError as e:
        raise HTTPException(400, str(e))
    assigned, claimed, skipped = device_links.bulk_assign(db, admin, rows)
    return {"assigned": assigned, "claimed": claimed, "skipped": skipped}


@router.patch("/devices/{device_id}")
def rename(device_id: int, body: schemas.DeviceRename, admin: m.User = Depends(require_admin),
           db: Session = Depends(get_db)):
    from .user_api import _rename
    d = _rename(db, admin, _dev(db, device_id), body.name)
    c = device_links.claim_for(db, d.id)
    return schemas.device_out(d, with_email=True, claim_email=c.email if c else None)


@router.post("/devices/{device_id}/assign")
def assign(device_id: int, body: schemas.AssignIn, admin: m.User = Depends(require_admin),
           db: Session = Depends(get_db)):
    d = _dev(db, device_id)
    email = device_links.norm_email(body.email)
    if email and ("@" not in email or len(email) > 320):
        raise HTTPException(400, "invalid email")
    device_links.assign(db, admin, d, email)
    db.refresh(d)
    c = device_links.claim_for(db, d.id)
    return schemas.device_out(d, with_email=True, claim_email=c.email if c else None)


@router.get("/devices/export.txt")
def export_txt(db: Session = Depends(get_db)):
    rows = db.scalars(select(m.Device).where(m.Device.status == "approved").order_by(m.Device.id)).all()
    lines = ["Device ID\tDevice Name\tDevice Platform"]
    for d in rows:
        name = re.sub(r"[\t\r\n]+", " ", d.name or "").strip()[:50] or d.udid[:50]
        lines.append(f"{d.udid}\t{name}\tios")
    return Response("\n".join(lines) + "\n", media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="apple-devices.txt"'})


@router.post("/devices/{device_id}/approve")
def approve(device_id: int, admin: m.User = Depends(require_admin), db: Session = Depends(get_db)):
    d = _dev(db, device_id)
    q = schemas.quota(db)
    if d.status not in ("approved", "disabled") and q["counted"] >= q["limit"]:
        raise HTTPException(409, "device limit reached")
    d.status = "approved"
    d.approved_at = d.approved_at or m.utcnow()
    db.commit()
    audit.record(db, admin, "device.approve", d.udid)
    job_id = jobs.after_device_change(db)
    q = schemas.quota(db)
    notify.send("Device approved", f"{d.name or d.udid} approved ({q['counted']}/{q['limit']} slots used)"
                + (" — device quota warning" if q["warning"] else ""))
    return JSONResponse({"device": schemas.device_out(d), "job_id": job_id, "quota": q}, status_code=202)


@router.post("/devices/{device_id}/reject")
def reject(device_id: int, admin: m.User = Depends(require_admin), db: Session = Depends(get_db)):
    d = _dev(db, device_id)
    if d.status != "pending":
        # approved/disabled devices stay counted by Apple; rejecting them would hide that
        raise HTTPException(409, "only pending devices can be rejected")
    d.status = "rejected"
    db.commit()
    audit.record(db, admin, "device.reject", d.udid)
    return schemas.device_out(d)


@router.post("/devices/{device_id}/disable")
def disable(device_id: int, admin: m.User = Depends(require_admin), db: Session = Depends(get_db)):
    d = _dev(db, device_id)
    if d.status not in ("approved", "disabled"):
        raise HTTPException(409, "only approved devices can be disabled")
    was = d.status
    d.status = "disabled"
    db.commit()
    audit.record(db, admin, "device.disable", d.udid)
    if was == "approved" and jobs.settings_asc_auto():
        jobs.enqueue(db, "apple_sync")
    return schemas.device_out(d)

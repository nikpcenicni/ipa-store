import re
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload
from ..db import get_db
from ..deps import admin_deps, require_admin
from .. import models as m, schemas
from ..services import audit, jobs, notify

router = APIRouter(prefix="/api/admin", dependencies=admin_deps)


def _dev(db, device_id: int) -> m.Device:
    d = db.get(m.Device, device_id)
    if d is None:
        raise HTTPException(404, "device not found")
    return d


@router.get("/devices")
def list_devices(db: Session = Depends(get_db)):
    rows = db.scalars(select(m.Device).options(joinedload(m.Device.user)).order_by(m.Device.id)).all()
    return {"devices": [schemas.device_out(d, with_email=True) for d in rows], "quota": schemas.quota(db)}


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

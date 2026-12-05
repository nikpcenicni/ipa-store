import os
from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from ..db import get_db
from .. import models as m
from ..services import install_tokens, manifest, signer, stats

router = APIRouter()
_OK = ("published", "superseded")


@router.get("/manifest/{app_id}.plist")
def get_manifest(app_id: int, t: str = "", db: Session = Depends(get_db)):
    tok = install_tokens.verify_token(t)
    if tok is None or tok[0] != app_id:
        raise HTTPException(403, "invalid or expired token")
    app = db.get(m.App, app_id)
    ver = db.get(m.AppVersion, tok[1])
    if app is None or ver is None or ver.app_id != app_id or ver.status not in _OK \
            or not os.path.exists(signer.signed_path(ver.id)):
        raise HTTPException(404, "not found")
    stats.inc_install()
    body = manifest.build_manifest(app.bundle_id, ver.version, app.name or app.bundle_id, ver.id, t)
    return Response(body, media_type="application/xml", headers={"Cache-Control": "no-store"})


@router.get("/ipas/{version_id}.ipa")
def get_ipa(version_id: int, t: str = "", db: Session = Depends(get_db)):
    tok = install_tokens.verify_token(t)
    if tok is None or tok[1] != version_id:
        raise HTTPException(403, "invalid or expired token")
    ver = db.get(m.AppVersion, version_id)
    path = signer.signed_path(version_id)
    if ver is None or ver.status not in _OK or not os.path.exists(path):
        raise HTTPException(404, "not found")
    return FileResponse(path, media_type="application/octet-stream", filename=f"{version_id}.ipa")

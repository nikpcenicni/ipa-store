import os
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from ..db import get_db
from .. import models as m
from ..services import install_tokens, installs, manifest, signer, stats

router = APIRouter()
_OK = ("published", "superseded")


# iOS sends HEAD before GET during an OTA install. HEAD gets the same checks and headers, no body, and is
# not counted as an install.
@router.api_route("/manifest/{app_id}.plist", methods=["GET", "HEAD"])
def get_manifest(request: Request, app_id: int, t: str = "", db: Session = Depends(get_db)):
    tok = install_tokens.verify_token(t)
    if tok is None or tok.app_id != app_id:
        raise HTTPException(403, "invalid or expired token")
    app = db.get(m.App, app_id)
    ver = db.get(m.AppVersion, tok.version_id)
    if app is None or ver is None or ver.app_id != app_id or ver.status not in _OK \
            or not os.path.exists(signer.signed_path(ver.id)):
        raise HTTPException(404, "not found")
    # the id the signed file carries (an admin's signing_bundle_id override), which iOS checks against the IPA
    body = manifest.build_manifest(ver.signed_bundle_id or app.bundle_id, ver.version, app.name or app.bundle_id,
                                   ver.id, t)
    headers = {"Cache-Control": "no-store"}
    if request.method == "HEAD":
        headers["Content-Length"] = str(len(body))
        return Response(b"", media_type="application/xml", headers=headers)
    stats.inc_install()
    installs.saw_device(t, request.headers.get("user-agent"))
    return Response(body, media_type="application/xml", headers=headers)


@router.api_route("/ipas/{version_id}.ipa", methods=["GET", "HEAD"])  # FileResponse answers HEAD without a body
def get_ipa(request: Request, version_id: int, t: str = "", db: Session = Depends(get_db)):
    tok = install_tokens.verify_token(t)
    if tok is None or tok.version_id != version_id:
        raise HTTPException(403, "invalid or expired token")
    ver = db.get(m.AppVersion, version_id)
    path = signer.signed_path(version_id)
    if ver is None or ver.status not in _OK or not os.path.exists(path):
        raise HTTPException(404, "not found")
    if request.method == "GET":  # iOS only downloads the file once the user agreed to install it
        installs.delivered(db, tok, ver, t, request.headers.get("user-agent"))
    return FileResponse(path, media_type="application/octet-stream", filename=f"{version_id}.ipa")

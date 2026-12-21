"""Wrapper around zsign. Cert files are only ever referenced by path."""
import os
import plistlib
import secrets
import subprocess
from ..config import settings
from .. import models as m
from . import source_sync, asc, entitlements


class SignError(RuntimeError):
    pass


def redact(text: str) -> str:
    pw = settings.p12_password
    return text.replace(pw, "***") if pw else text


def raw_path(sha: str) -> str:
    return os.path.join(settings.storage_dir, "raw", f"{sha}.ipa")


def signed_path(version_id: int) -> str:
    return os.path.join(settings.storage_dir, "signed", f"{version_id}.ipa")


def ensure_raw(db, version: m.AppVersion, log) -> str:
    if version.sha256 and os.path.exists(raw_path(version.sha256)):
        return raw_path(version.sha256)
    if not version.download_url:
        raise SignError("raw IPA missing and no download_url")
    version.status = "downloading"
    db.commit()
    log(f"downloading {version.download_url}")
    sha, size, path = source_sync.download_ipa(version.download_url,
                                               os.path.join(settings.storage_dir, "raw"))
    version.sha256, version.size = sha, size
    db.commit()
    log(f"downloaded {size} bytes sha256={sha}")
    src = db.get(m.Source, version.source_id) if version.source_id else None
    if src is not None and src.kind == "github":
        from . import github, ipa_info
        try:
            github.adopt_ipa_info(db, version, ipa_info.read_info(path), log)
        except ipa_info.BadIpa as e:
            raise SignError(f"downloaded file is not a valid IPA: {e}") from e
    return path


def write_entitlements(raw: str, out_dir: str, log) -> str | None:
    """Build the entitlements file for this IPA (see services/entitlements.py). None = let zsign use the
    profile's entitlements, the old behaviour, when SIGNING_TEAM_ID is not set."""
    team = settings.signing_team_id
    if not team:
        log("warning: SIGNING_TEAM_ID is not set, so zsign copies the profile's entitlements; with a wildcard "
            "profile the app installs but will not launch")
        return None
    try:
        bundle_id, app_ents = entitlements.read_app(raw)
    except entitlements.EntitlementsError as e:
        log(f"could not read the app's entitlements ({e}); signing with the minimal set")
        from . import ipa_info
        bundle_id, app_ents = ipa_info.read_info(raw)["bundle_id"], {}
    ents, dropped = entitlements.build(app_ents, bundle_id, team)
    log(f"entitlements: application-identifier={ents['application-identifier']}, "
        f"keychain-access-groups={ents['keychain-access-groups']}")
    if dropped:
        log("dropped entitlements a wildcard Ad Hoc profile cannot grant: " + ", ".join(dropped))
    path = os.path.join(out_dir, f".ents-{secrets.token_hex(6)}.plist")
    with open(path, "wb") as f:
        plistlib.dump(ents, f, fmt=plistlib.FMT_XML)
    return path


def sign_version(db, version: m.AppVersion, log):
    """Sign (or re-sign) a version. Status handling: published/superseded keep their status."""
    keep = version.status in ("published", "superseded")
    p12_path, prov_path = asc.signing_paths()
    for label, p in (("P12_PATH", p12_path), ("PROV_PATH", prov_path)):
        if not os.path.exists(p):
            raise SignError(f"{label} does not exist: {p}")
    try:
        raw = ensure_raw(db, version, log)
        if not keep:
            version.status = "signing"
            db.commit()
        out = signed_path(version.id)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        tmp = os.path.join(os.path.dirname(out), f"{version.id}.{secrets.token_hex(4)}.tmp.ipa")
        ents_path = write_entitlements(raw, os.path.dirname(out), log)
        cmd = [settings.zsign_bin, "-f", "-k", p12_path]
        if settings.p12_password:
            cmd += ["-p", settings.p12_password]
        cmd += ["-m", prov_path]
        if ents_path:
            cmd += ["-e", ents_path]
        cmd += ["-o", tmp, raw]
        log("run: " + redact(" ".join(cmd)))
        try:
            proc = subprocess.run(cmd, shell=False, capture_output=True, text=True, timeout=600)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise SignError(redact(f"zsign failed to run: {e}")) from e
        for line in redact((proc.stdout or "") + (proc.stderr or "")).splitlines()[-40:]:
            log("zsign: " + line)
        if proc.returncode != 0 or not os.path.exists(tmp):
            raise SignError(f"zsign exited with {proc.returncode}")
        os.replace(tmp, out)
        version.signed_at = m.utcnow()
        version.error = None
        if not keep:
            version.status = "signed"
        db.commit()
        log(f"signed version {version.id}")
    except Exception as e:
        db.rollback()
        version = db.get(m.AppVersion, version.id)
        version.error = redact(str(e))[:1000]
        if not keep:
            version.status = "failed"
        db.commit()
        raise
    finally:
        try:
            if "tmp" in locals() and os.path.exists(tmp):
                os.unlink(tmp)
            if locals().get("ents_path") and os.path.exists(ents_path):
                os.unlink(ents_path)
        except OSError:
            pass

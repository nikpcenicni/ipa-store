"""Wrapper around zsign. Cert files are only ever referenced by path."""
import os
import plistlib
import secrets
import shutil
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
        path = raw_path(version.sha256)
    else:
        path = _download(db, version, log)
    # GitHub versions are checked against their app until they have been signed once (also on a retry, when the
    # IPA is already on disk), so a mismatched release asset can never be signed as that app.
    src = db.get(m.Source, version.source_id) if version.source_id else None
    if src is not None and src.kind == "github" and version.signed_at is None:
        from . import github, ipa_info
        try:
            github.adopt_ipa_info(db, version, ipa_info.read_info(path), log)
        except ipa_info.BadIpa as e:
            raise SignError(f"downloaded file is not a valid IPA: {e}") from e
        except github.NotThisApp as e:
            raise SignError(str(e)) from e
    from . import icons
    # apps without an iconURL (uploads, GitHub, source entries without one); a no-op once an icon is cached
    if icons.from_ipa(db, version.app_id, path):
        log("icon taken from the IPA")
    return path


def _download(db, version: m.AppVersion, log) -> str:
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
    return path


def _dump(ents: dict, path: str):
    with open(path, "wb") as f:
        plistlib.dump(ents, f, fmt=plistlib.FMT_XML)


def renamed(bundle_id: str, old_main: str, new_main: str | None) -> str:
    """The id zsign -b gives a bundle: it replaces every occurrence of the main app's original id in the
    CFBundleIdentifier of each nested .app/.appex (ZBundle::ModifyPluginsBundleId, ZUtil::StringReplace)."""
    return bundle_id.replace(old_main, new_main) if new_main and old_main else bundle_id


def _check_renamed(where: str, new_id: str, main_id: str, log):
    if not new_id.startswith(main_id + "."):
        log(f"warning: {where.split('/', 2)[-1]} will be signed as {new_id}, which is not prefixed by the app's "
            f"bundle ID {main_id}; iOS refuses to install the app")


def write_entitlements(raw: str, out_dir: str, log,
                       new_bundle_id: str | None = None) -> tuple[str | None, str | None, list[str]]:
    """Build the entitlements for this IPA (see services/entitlements.py).

    `new_bundle_id` is the app's signing_bundle_id (zsign -b): the entitlements then use the ids zsign gives the
    main app and its nested bundles. Returns (file for zsign -e, directory for ZSIGN_ENTITLEMENTS_DIR, bundle ids
    of nested bundles written there). (None, None, []) = let zsign use the profile's entitlements, the old
    behaviour, when SIGNING_TEAM_ID is not set."""
    team = settings.signing_team_id
    if not team:
        log("warning: SIGNING_TEAM_ID is not set, so zsign copies the profile's entitlements; with a wildcard "
            "profile the app installs but will not launch")
        if new_bundle_id:
            try:
                from . import ipa_info
                old = ipa_info.read_info(raw)["bundle_id"]
                for where, ext_id, _ in entitlements.read_nested(raw):
                    _check_renamed(where, renamed(ext_id, old, new_bundle_id), new_bundle_id, log)
            except Exception as e:  # noqa: BLE001 - only a check; zsign reports a broken IPA itself
                log(f"could not read the app extensions ({e})")
        return None, None, []
    try:
        bundle_id, app_ents = entitlements.read_app(raw)
    except entitlements.EntitlementsError as e:
        log(f"could not read the app's entitlements ({e}); signing with the minimal set")
        from . import ipa_info
        bundle_id, app_ents = ipa_info.read_info(raw)["bundle_id"], {}
    main_id = new_bundle_id or bundle_id
    if new_bundle_id:
        log(f"bundle ID override: {bundle_id} is signed as {main_id}")
    ents, dropped = entitlements.build(app_ents, main_id, team)
    log(f"entitlements: application-identifier={ents['application-identifier']}, "
        f"keychain-access-groups={ents['keychain-access-groups']}")
    if dropped:
        log("dropped entitlements a wildcard Ad Hoc profile cannot grant: " + ", ".join(dropped))
    path = os.path.join(out_dir, f".ents-{secrets.token_hex(6)}.plist")
    _dump(ents, path)

    try:
        nested = entitlements.read_nested(raw)
    except entitlements.EntitlementsError as e:
        log(f"could not read the app extensions ({e}); they get the main app's entitlements")
        nested = []
    if not nested:
        return path, None, []
    ents_dir = os.path.join(out_dir, f".ents-{secrets.token_hex(6)}.d")
    os.mkdir(ents_dir, 0o700)
    written = []
    for where, orig_id, ext_ents in nested:
        ext_id = renamed(orig_id, bundle_id, new_bundle_id)
        if ext_id in written or ext_id == main_id or not entitlements.BUNDLE_ID_RE.match(ext_id):
            continue
        if new_bundle_id:
            _check_renamed(where, ext_id, main_id, log)
        if ext_ents is None:
            log(f"could not read the entitlements of {where.split('/', 2)[-1]}; signing it with the minimal set")
        built, ext_dropped = entitlements.build(ext_ents or {}, ext_id, team)
        _dump(built, os.path.join(ents_dir, f"{ext_id}.plist"))
        written.append(ext_id)
        log(f"entitlements for {where.split('/', 2)[-1]}: application-identifier={built['application-identifier']}"
            + (f"; dropped {', '.join(ext_dropped)}" if ext_dropped else ""))
    return path, ents_dir, written


def _check_per_bundle(output: str, expected: list[str], log):
    """The store's zsign patch logs each bundle it signed with its own entitlements; stock zsign doesn't."""
    missing = [b for b in expected if f"{b} (per bundle)" not in output]
    if missing:
        log("warning: zsign did not apply per-bundle entitlements to " + ", ".join(missing)
            + "; they were signed with the main app's application-identifier. ZSIGN_BIN must be the store's "
            "patched zsign (backend/zsign/), as built into the backend image")


def zsign_env(ents_dir: str | None) -> dict:
    """zsign's environment: P12_PASSWORD as ZSIGN_P12_PASSWORD (never on the command line, which every process
    in the container can read) and the per-bundle entitlements directory. Values of these two inherited from the
    backend's own environment are never passed on."""
    env = {k: v for k, v in os.environ.items() if k not in ("ZSIGN_P12_PASSWORD", "ZSIGN_ENTITLEMENTS_DIR")}
    if settings.p12_password:
        env["ZSIGN_P12_PASSWORD"] = settings.p12_password
    if ents_dir:
        env["ZSIGN_ENTITLEMENTS_DIR"] = ents_dir
    return env


def sign_version(db, version: m.AppVersion, log) -> m.AppVersion:
    """Sign (or re-sign) a version. Status handling: published/superseded keep their status. Returns the version that was
    signed: another one when the release turns out to be a version uploaded before."""
    from . import github
    try:
        return _sign_version(db, version, log)
    except github.SameAsUpload as same:
        if same.version.status in ("signed", "published", "superseded"):
            return same.version
        return _sign_version(db, same.version, log)


def _sign_version(db, version: m.AppVersion, log) -> m.AppVersion:
    from . import github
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
        app = version.app
        override = (app.signing_bundle_id or None) if app is not None else None
        ents_path, ents_dir, nested = write_entitlements(raw, os.path.dirname(out), log, override)
        cmd = [settings.zsign_bin, "-f", "-k", p12_path, "-m", prov_path]
        if override:
            cmd += ["-b", override]
        if ents_path:
            cmd += ["-e", ents_path]
        cmd += ["-o", tmp, raw]
        log("run: " + redact(" ".join(cmd)))
        prov_stat = os.stat(prov_path)  # metadata only, for "profile changed" (contents are never read)
        try:
            proc = subprocess.run(cmd, shell=False, capture_output=True, text=True, timeout=600,
                                  env=zsign_env(ents_dir))
        except (OSError, subprocess.TimeoutExpired) as e:
            raise SignError(redact(f"zsign failed to run: {e}")) from e
        for line in redact((proc.stdout or "") + (proc.stderr or "")).splitlines()[-40:]:
            log("zsign: " + line)
        if proc.returncode != 0 or not os.path.exists(tmp):
            if settings.p12_password:
                log("hint: the password is passed in ZSIGN_P12_PASSWORD, which only the store's patched zsign "
                    "reads (backend/zsign/, built into the backend image); stock zsign cannot open the .p12")
            raise SignError(f"zsign exited with {proc.returncode}")
        _check_per_bundle((proc.stdout or "") + (proc.stderr or ""), nested, log)
        os.replace(tmp, out)
        version.signed_at = m.utcnow()
        version.signed_profile_mtime_ns, version.signed_profile_size = prov_stat.st_mtime_ns, prov_stat.st_size
        version.signed_bundle_id = override or (app.bundle_id if app is not None else None)
        version.error = None
        if not keep:
            version.status = "signed"
        db.commit()
        log(f"signed version {version.id}")
        return version
    except github.SameAsUpload:
        raise  # nothing failed; sign_version goes on with the uploaded version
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
            if locals().get("ents_dir") and os.path.isdir(ents_dir):
                shutil.rmtree(ents_dir)
        except OSError:
            pass

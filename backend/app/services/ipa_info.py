"""Read Info.plist from an IPA entirely in memory (never extracts to disk)."""
import plistlib
import re
import zipfile

MAX_PLIST = 8 * 1024 * 1024
_RE = re.compile(r"^Payload/[^/]+\.app/Info\.plist$")


class BadIpa(ValueError):
    pass


def read_info(path_or_file) -> dict:
    try:
        with zipfile.ZipFile(path_or_file) as zf:
            names = [i for i in zf.infolist() if _RE.match(i.filename)]
            if not names:
                raise BadIpa("Payload/*.app/Info.plist not found")
            info = names[0]
            if info.file_size > MAX_PLIST:
                raise BadIpa("Info.plist too large")
            with zf.open(info) as f:
                data = f.read(MAX_PLIST + 1)
            if len(data) > MAX_PLIST:
                raise BadIpa("Info.plist too large")
    except zipfile.BadZipFile as e:
        raise BadIpa("not a valid zip/IPA") from e
    try:
        plist = plistlib.loads(data)  # handles XML and binary plists
    except Exception as e:  # noqa: BLE001
        raise BadIpa(f"bad Info.plist: {e}") from e
    bundle_id = plist.get("CFBundleIdentifier")
    version = plist.get("CFBundleShortVersionString") or plist.get("CFBundleVersion")
    if not bundle_id or not version:
        raise BadIpa("Info.plist lacks CFBundleIdentifier/version")
    return {"bundle_id": str(bundle_id), "version": str(version),
            "build_version": str(plist.get("CFBundleVersion") or ""),
            "name": str(plist.get("CFBundleDisplayName") or plist.get("CFBundleName") or bundle_id)}

"""Entitlements for re-signing an app with the store's wildcard Ad Hoc profile.

Without an entitlements file zsign copies the profile's entitlements into the app unchanged. For a wildcard
profile those are not valid app entitlements: `application-identifier` becomes the literal `TEAMID.*` (the app
installs but will not launch), and newer profiles carry `com.apple.security.hardened-process.*` keys the app
never asked for. So the store builds the file itself from the app's *own* entitlements, read from the code
signature of its main executable (the third-party IPA, never the profile or certificate, which Python must not
read):

- `application-identifier` = `TEAMID.<bundle id>`, `com.apple.developer.team-identifier` = `TEAMID`
- keychain access groups moved from the original team to `TEAMID`
- `get-task-allow` = false
- only keys a wildcard App ID can grant are kept; everything else (App Groups, push, iCloud, associated
  domains, WeatherKit, hardened-process keys, ...) is dropped and reported.

App extensions (`PlugIns/*.appex`) and nested apps get their own file built the same way from their own
binary and bundle id. Stock zsign applies one `-e` file to every executable; the store's image carries a
small zsign patch (backend/zsign/) that picks `<dir>/<bundle id>.plist` per bundle instead.
"""
import plistlib
import re
import struct
import zipfile

from .ipa_info import MAX_PLIST

TEAM_RE = re.compile(r"^[A-Z0-9]{10}$")
MAX_EXECUTABLE = 512 * 1024 * 1024
ALLOWED = {"application-identifier", "com.apple.developer.team-identifier", "keychain-access-groups",
           "get-task-allow"}
_INFO_RE = re.compile(r"^Payload/[^/]+\.app/Info\.plist$")

FAT_MAGIC, FAT_MAGIC_64 = 0xCAFEBABE, 0xCAFEBABF
MH_MAGIC, MH_MAGIC_64 = 0xFEEDFACE, 0xFEEDFACF
LC_CODE_SIGNATURE = 0x1D
CSMAGIC_EMBEDDED_SIGNATURE = 0xFADE0CC0
CSMAGIC_EMBEDDED_ENTITLEMENTS = 0xFADE7171
CPU_TYPE_ARM64 = 0x0100000C


class EntitlementsError(ValueError):
    pass


def _read(f, offset: int, size: int) -> bytes:
    f.seek(offset)
    data = f.read(size)
    if len(data) != size:
        raise EntitlementsError("truncated Mach-O")
    return data


def _slice_offset(f) -> int:
    """Offset of the Mach-O to read: the arm64 slice of a fat binary (else its first), or 0."""
    magic = struct.unpack(">I", _read(f, 0, 4))[0]
    if magic not in (FAT_MAGIC, FAT_MAGIC_64):
        return 0
    n = struct.unpack(">I", _read(f, 4, 4))[0]
    if not 0 < n <= 16:
        raise EntitlementsError("bad fat header")
    arches = []
    for i in range(n):
        if magic == FAT_MAGIC:
            cpu, _, off, _, _ = struct.unpack(">iiIII", _read(f, 8 + i * 20, 20))
        else:
            cpu, _, off, _, _, _ = struct.unpack(">iiQQII", _read(f, 8 + i * 32, 32))
        arches.append((cpu, off))
    return next((off for cpu, off in arches if cpu == CPU_TYPE_ARM64), arches[0][1])


def entitlements_from_macho(f) -> dict:
    """Entitlements embedded in a Mach-O's code signature ({} when it has none). `f` is seekable."""
    base = _slice_offset(f)
    magic = struct.unpack("<I", _read(f, base, 4))[0]
    if magic == MH_MAGIC_64:
        hdr = 32
    elif magic == MH_MAGIC:
        hdr = 28
    else:
        raise EntitlementsError("not a little-endian Mach-O")
    ncmds, sizeofcmds = struct.unpack("<II", _read(f, base + 16, 8))
    if ncmds > 4096 or sizeofcmds > 16 * 1024 * 1024:
        raise EntitlementsError("bad Mach-O header")
    cmds = _read(f, base + hdr, sizeofcmds)
    pos = 0
    for _ in range(ncmds):
        if pos + 8 > len(cmds):
            raise EntitlementsError("bad load command")
        cmd, size = struct.unpack_from("<II", cmds, pos)
        if size < 8:
            raise EntitlementsError("bad load command")
        if cmd == LC_CODE_SIGNATURE:
            dataoff, datasize = struct.unpack_from("<II", cmds, pos + 8)
            return _from_superblob(_read(f, base + dataoff, min(datasize, 64 * 1024 * 1024)))
        pos += size
    return {}


def _from_superblob(sig: bytes) -> dict:
    if len(sig) < 12:
        raise EntitlementsError("bad code signature")
    magic, _, count = struct.unpack_from(">III", sig, 0)
    if magic != CSMAGIC_EMBEDDED_SIGNATURE or count > 64:
        raise EntitlementsError("bad code signature")
    for i in range(count):
        if 12 + i * 8 + 8 > len(sig):
            raise EntitlementsError("bad code signature")
        _, off = struct.unpack_from(">II", sig, 12 + i * 8)
        if off + 8 > len(sig):
            raise EntitlementsError("bad code signature")
        bmagic, blen = struct.unpack_from(">II", sig, off)
        if bmagic == CSMAGIC_EMBEDDED_ENTITLEMENTS:
            if blen < 8 or off + blen > len(sig) or blen - 8 > MAX_PLIST:
                raise EntitlementsError("bad entitlements blob")
            try:
                ents = plistlib.loads(sig[off + 8:off + blen])
            except Exception as e:  # noqa: BLE001
                raise EntitlementsError(f"bad entitlements plist: {e}") from e
            if not isinstance(ents, dict):
                raise EntitlementsError("entitlements are not a dictionary")
            return ents
    return {}


def read_app(ipa_path: str) -> tuple[str, dict]:
    """(bundle id, entitlements of the main executable) of an IPA, read in memory without extracting."""
    try:
        with zipfile.ZipFile(ipa_path) as zf:
            info = next((i for i in zf.infolist() if _INFO_RE.match(i.filename)), None)
            if info is None or info.file_size > MAX_PLIST:
                raise EntitlementsError("Payload/*.app/Info.plist not found")
            plist = plistlib.loads(zf.read(info))
            bundle_id, exe = plist.get("CFBundleIdentifier"), plist.get("CFBundleExecutable")
            if not isinstance(bundle_id, str) or not bundle_id:
                raise EntitlementsError("Info.plist lacks CFBundleIdentifier")
            return bundle_id, _executable_entitlements(zf, info.filename.rsplit("/", 1)[0], exe)
    except (zipfile.BadZipFile, plistlib.InvalidFileException, struct.error, OSError) as e:
        raise EntitlementsError(f"cannot read app entitlements: {e}") from e


_NESTED_RE = re.compile(r"^(Payload/[^/]+\.app/(?:[^/]+/)*?[^/]+\.(?:appex|app))/Info\.plist$")
# A bundle id becomes a file name for zsign (<dir>/<bundle id>.plist), so it must not be able to name a path.
BUNDLE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]{0,254}$")
MAX_NESTED = 64


def _executable_entitlements(zf: zipfile.ZipFile, bundle_dir: str, exe) -> dict:
    if not isinstance(exe, str) or not exe or "/" in exe or exe in (".", ".."):
        raise EntitlementsError("Info.plist lacks a valid CFBundleExecutable")
    try:
        binfo = zf.getinfo(f"{bundle_dir}/{exe}")
    except KeyError as e:
        raise EntitlementsError(f"executable {exe!r} not found") from e
    if binfo.file_size > MAX_EXECUTABLE:
        raise EntitlementsError("executable too large")
    with zf.open(binfo) as f:
        return entitlements_from_macho(f)


def read_nested(ipa_path: str) -> list[tuple[str, str, dict | None]]:
    """(path inside the IPA, bundle id, entitlements or None if unreadable) of every app extension and
    nested app (e.g. a watch app) in an IPA. zsign signs each of them separately; see services/signer.py."""
    out = []
    try:
        with zipfile.ZipFile(ipa_path) as zf:
            for info in zf.infolist():
                mt = _NESTED_RE.match(info.filename)
                if not mt or info.file_size > MAX_PLIST:
                    continue
                if len(out) >= MAX_NESTED:
                    raise EntitlementsError("too many nested bundles")
                try:
                    plist = plistlib.loads(zf.read(info))
                except Exception:  # noqa: BLE001 - a broken nested Info.plist: zsign will fail on it too
                    continue
                bundle_id = plist.get("CFBundleIdentifier") if isinstance(plist, dict) else None
                if not isinstance(bundle_id, str) or not BUNDLE_ID_RE.match(bundle_id):
                    continue
                try:
                    ents = _executable_entitlements(zf, mt.group(1), plist.get("CFBundleExecutable"))
                except (EntitlementsError, struct.error, OSError, zipfile.BadZipFile):
                    ents = None
                out.append((mt.group(1), bundle_id, ents))
    except (zipfile.BadZipFile, OSError) as e:
        raise EntitlementsError(f"cannot read nested bundles: {e}") from e
    return out


def _old_team(ents: dict) -> str | None:
    t = ents.get("com.apple.developer.team-identifier")
    if isinstance(t, str) and t:
        return t
    a = ents.get("application-identifier")
    if isinstance(a, str) and "." in a:
        return a.split(".", 1)[0]
    return None


def build(app_ents: dict, bundle_id: str, team_id: str) -> tuple[dict, list[str]]:
    """(entitlements to sign with, sorted names of the app's entitlements that were dropped)."""
    if not TEAM_RE.match(team_id):
        raise EntitlementsError("SIGNING_TEAM_ID must be the 10-character Apple team ID")
    old = _old_team(app_ents)
    groups = []
    for g in app_ents.get("keychain-access-groups") or []:
        if not isinstance(g, str):
            continue
        if old and g.startswith(old + "."):
            g = team_id + g[len(old):]
        if (g.startswith(team_id + ".") or g == "com.apple.token") and g not in groups:
            groups.append(g)
    if not groups:
        groups = [f"{team_id}.{bundle_id}"]
    out = {"application-identifier": f"{team_id}.{bundle_id}",
           "com.apple.developer.team-identifier": team_id,
           "keychain-access-groups": groups,
           "get-task-allow": False}
    dropped = sorted(k for k in app_ents if k not in ALLOWED)
    return out, dropped

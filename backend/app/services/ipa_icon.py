"""Find the app icon inside an IPA and return it as a standard PNG (pure Python, in memory).

Only Payload/<name>.app/Info.plist and PNG files directly inside Payload/<name>.app/ are opened; nothing is
extracted to disk or executed, and embedded.mobileprovision is never read. Xcode stores icons in Apple's CgBI
PNG variant (raw deflate without a zlib header, BGRA pixels with premultiplied alpha), which browsers cannot
show, so those are converted to a normal RGBA PNG.
"""
import plistlib
import re
import struct
import zipfile
import zlib

from .ipa_info import MAX_PLIST

SIG = b"\x89PNG\r\n\x1a\n"
MAX_MEMBER = 2 * 1024 * 1024      # compressed and declared uncompressed size of one PNG in the zip
MAX_CANDIDATES = 64
MAX_DIM = 1024
MAX_OUT = 1024 * 1024             # same cap as icons fetched from an iconURL
_INFO = re.compile(r"^Payload/[^/]+\.app/Info\.plist$")
_SUFFIX = re.compile(r"^(@[23]x)?(~ipad|~iphone)?\.png$")


class BadPng(ValueError):
    pass


def _chunks(data: bytes):
    """Yield (type, payload) of each chunk. Raises BadPng on truncated data."""
    if not data.startswith(SIG):
        raise BadPng("not a PNG")
    pos = len(SIG)
    while pos + 8 <= len(data):
        length, = struct.unpack(">I", data[pos:pos + 4])
        ctype = data[pos + 4:pos + 8]
        end = pos + 8 + length
        if end + 4 > len(data):
            raise BadPng("truncated chunk")
        yield ctype, data[pos + 8:end]
        if ctype == b"IEND":
            return
        pos = end + 4
    raise BadPng("no IEND")


def _ihdr(data: bytes) -> tuple[bool, int, int, int, int, int]:
    """(is_cgbi, width, height, bit depth, colour type, interlace) from the first chunks."""
    cgbi = False
    for ctype, body in _chunks(data):
        if ctype == b"CgBI":
            cgbi = True
            continue
        if ctype != b"IHDR" or len(body) != 13:
            raise BadPng("IHDR missing")
        w, h, depth, ct, _comp, _flt, il = struct.unpack(">IIBBBBB", body)
        return cgbi, w, h, depth, ct, il
    raise BadPng("IHDR missing")


def _chunk(ctype: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + ctype + body + struct.pack(">I", zlib.crc32(ctype + body) & 0xFFFFFFFF)


def _unfilter(raw: bytes, width: int, height: int, bpp: int) -> bytearray:
    stride = width * bpp
    out = bytearray(stride * height)
    prev = bytearray(stride)
    pos = 0
    for y in range(height):
        ft = raw[pos]
        line = bytearray(raw[pos + 1:pos + 1 + stride])
        pos += 1 + stride
        if ft == 0:
            pass
        elif ft == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 0xFF
        elif ft == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif ft == 3:
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ft == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pred = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                line[i] = (line[i] + pred) & 0xFF
        else:
            raise BadPng(f"bad filter type {ft}")
        out[y * stride:(y + 1) * stride] = line
        prev = line
    return out


def cgbi_to_png(data: bytes) -> bytes:
    """Convert an Apple CgBI PNG to a standard PNG. Raises BadPng."""
    cgbi, w, h, depth, ct, il = _ihdr(data)
    if not cgbi:
        raise BadPng("not a CgBI PNG")
    if not (0 < w <= MAX_DIM and 0 < h <= MAX_DIM):
        raise BadPng(f"icon is {w}x{h}, larger than {MAX_DIM}x{MAX_DIM}")
    if depth != 8 or ct not in (2, 6) or il != 0:
        raise BadPng("unsupported CgBI format (only 8-bit RGB/RGBA, not interlaced)")
    bpp = 4 if ct == 6 else 3
    expected = h * (1 + w * bpp)
    idat = b"".join(body for ctype, body in _chunks(data) if ctype == b"IDAT")
    d = zlib.decompressobj(-15)  # raw deflate, no zlib header
    try:
        raw = d.decompress(idat, expected + 1)
    except zlib.error as e:
        raise BadPng(f"bad image data: {e}") from e
    if len(raw) != expected:
        raise BadPng("image data has the wrong size")
    px = _unfilter(raw, w, h, bpp)
    if bpp == 4:
        b, g, r, a = px[0::4], px[1::4], px[2::4], px[3::4]
        # un-premultiply: c * 255 / a, rounded; fully transparent pixels become black
        for i, al in enumerate(a):
            if al == 0:
                r[i] = g[i] = b[i] = 0
            elif al != 255:
                half = al >> 1
                r[i] = min(255, (r[i] * 255 + half) // al)
                g[i] = min(255, (g[i] * 255 + half) // al)
                b[i] = min(255, (b[i] * 255 + half) // al)
        px[0::4], px[1::4], px[2::4], px[3::4] = r, g, b, a
    else:
        px[0::3], px[2::3] = px[2::3], px[0::3]
    stride = w * bpp
    lines = b"".join(b"\x00" + bytes(px[y * stride:(y + 1) * stride]) for y in range(h))  # filter 0 on every line
    ihdr = struct.pack(">IIBBBBB", w, h, 8, ct, 0, 0, 0)
    out = SIG + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(lines, 9)) + _chunk(b"IEND", b"")
    if len(out) > MAX_OUT:
        raise BadPng("converted icon too large")
    return out


def to_standard_png(data: bytes) -> bytes:
    """A browser-safe PNG for these bytes: CgBI is converted, a normal PNG is checked and kept. Raises BadPng."""
    cgbi, w, h, _d, _ct, _il = _ihdr(data)
    if cgbi:
        return cgbi_to_png(data)
    if not (0 < w <= MAX_DIM and 0 < h <= MAX_DIM):
        raise BadPng(f"icon is {w}x{h}, larger than {MAX_DIM}x{MAX_DIM}")
    if len(data) > MAX_OUT:
        raise BadPng("icon too large")
    list(_chunks(data))  # structure check: every chunk present up to IEND
    return data


def _icon_names(plist: dict) -> list[str]:
    names: list[str] = []

    def add(v):
        if isinstance(v, str) and v:
            n = v[:-4] if v.lower().endswith(".png") else v
            if n and "/" not in n and n.lower() not in names:
                names.append(n.lower())

    for key in ("CFBundleIcons", "CFBundleIcons~ipad"):
        icons = plist.get(key)
        primary = icons.get("CFBundlePrimaryIcon") if isinstance(icons, dict) else None
        if isinstance(primary, dict):
            files = primary.get("CFBundleIconFiles")
            for f in files if isinstance(files, list) else []:
                add(f)
            add(primary.get("CFBundleIconName"))
    files = plist.get("CFBundleIconFiles")
    for f in files if isinstance(files, list) else []:
        add(f)
    add(plist.get("CFBundleIconFile"))
    return names


def _matches(filename: str, names: list[str]) -> bool:
    low = filename.lower()
    return any(low.startswith(n) and _SUFFIX.match(low[len(n):]) for n in names)


def extract(path_or_file) -> bytes | None:
    """The largest icon named in Info.plist as a standard PNG, or None when there is none usable."""
    try:
        with zipfile.ZipFile(path_or_file) as zf:
            infos = [i for i in zf.infolist() if _INFO.match(i.filename)]
            if not infos or infos[0].file_size > MAX_PLIST:
                return None
            info = infos[0]
            app_dir = info.filename[:-len("Info.plist")]
            with zf.open(info) as f:
                pdata = f.read(MAX_PLIST + 1)
            if len(pdata) > MAX_PLIST:
                return None
            try:
                plist = plistlib.loads(pdata)
            except Exception:  # noqa: BLE001
                return None
            names = _icon_names(plist) if isinstance(plist, dict) else []
            if not names:
                return None
            cands = [i for i in zf.infolist()
                     if i.filename.startswith(app_dir) and "/" not in i.filename[len(app_dir):]
                     and _matches(i.filename[len(app_dir):], names)
                     and not i.is_dir() and i.file_size <= MAX_MEMBER and i.compress_size <= MAX_MEMBER]
            sized = []
            for i in cands[:MAX_CANDIDATES]:
                data = _read(zf, i)
                try:
                    _cgbi, w, h, *_ = _ihdr(data) if data else (False, 0, 0)
                except BadPng:
                    continue
                if 0 < w <= MAX_DIM and 0 < h <= MAX_DIM:
                    sized.append((w * h, i))
            for _area, i in sorted(sized, key=lambda t: -t[0]):  # largest first; next one if it does not convert
                data = _read(zf, i)
                try:
                    return to_standard_png(data) if data else None
                except BadPng:
                    continue
    except (zipfile.BadZipFile, OSError):
        return None
    return None


def _read(zf: zipfile.ZipFile, info: zipfile.ZipInfo) -> bytes | None:
    try:
        with zf.open(info) as f:
            data = f.read(MAX_MEMBER + 1)
    except (zipfile.BadZipFile, zlib.error, OSError, NotImplementedError, RuntimeError, EOFError):
        return None
    return data if len(data) <= MAX_MEMBER else None

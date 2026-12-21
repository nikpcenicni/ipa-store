"""Install links need an approved device, icons from IPAs (CgBI), RP-initiated logout."""
import base64
import io
import plistlib
import struct
import zipfile
import zlib
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from app import auth, db as dbm, models as m
from app.services import icons, ipa_icon, jobs, source_sync
from conftest import H, give_approved_device, login
from test_app import FakeOidc, Remote, add_source, seed_published


# ------------------------------------------------------------------ PNG helpers (independent of ipa_icon)

def _chunk(t: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + t + body + struct.pack(">I", zlib.crc32(t + body) & 0xFFFFFFFF)


def _filter(rows: list[bytes], bpp: int) -> bytes:
    """Filter each row with a different PNG filter type (0..4, cycling) so un-filtering is fully exercised."""
    out, prev = bytearray(), bytes(len(rows[0]))
    for y, row in enumerate(rows):
        ft = y % 5
        line = bytearray()
        for i, x in enumerate(row):
            a = row[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if ft == 0:
                pred = 0
            elif ft == 1:
                pred = a
            elif ft == 2:
                pred = b
            elif ft == 3:
                pred = (a + b) >> 1
            else:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pred = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
            line.append((x - pred) & 0xFF)
        out += bytes([ft]) + line
        prev = row
    return bytes(out)


def rgba_pixels(w: int, h: int) -> list[list[tuple[int, int, int, int]]]:
    """A gradient with opaque, half-transparent and fully transparent pixels."""
    px = []
    for y in range(h):
        row = []
        for x in range(w):
            a = (255, 128, 0, 64)[(x + y) % 4]
            row.append(((x * 37) % 256, (y * 53) % 256, ((x + y) * 11) % 256, a))
        px.append(row)
    return px


def make_cgbi(px, color_type=6) -> bytes:
    """Apple's variant: CgBI chunk first, BGRA with premultiplied alpha, raw deflate (no zlib header)."""
    h, w = len(px), len(px[0])
    bpp = 4 if color_type == 6 else 3
    rows = []
    for row in px:
        line = bytearray()
        for r, g, b, a in row:
            if bpp == 4:
                line += bytes([b * a // 255, g * a // 255, r * a // 255, a])
            else:
                line += bytes([b, g, r])
        rows.append(bytes(line))
    co = zlib.compressobj(9, zlib.DEFLATED, -15)
    idat = co.compress(_filter(rows, bpp)) + co.flush()
    ihdr = struct.pack(">IIBBBBB", w, h, 8, color_type, 0, 0, 0)
    return (ipa_icon.SIG + _chunk(b"CgBI", b"\x50\x00\x20\x06") + _chunk(b"IHDR", ihdr)
            + _chunk(b"IDAT", idat[: len(idat) // 2]) + _chunk(b"IDAT", idat[len(idat) // 2:]) + _chunk(b"IEND", b""))


def make_png(w: int, h: int, fill=(10, 20, 30, 255)) -> bytes:
    raw = b"".join(b"\x00" + bytes(fill) * w for _ in range(h))
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    return ipa_icon.SIG + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw)) + _chunk(b"IEND", b"")


def decode_png(data: bytes):
    """Minimal standard-PNG decoder for the store's output (checks every CRC and the zlib stream)."""
    assert data.startswith(ipa_icon.SIG)
    pos, idat, ihdr, types = 8, b"", None, []
    while pos < len(data):
        n, = struct.unpack(">I", data[pos:pos + 4])
        t, body = data[pos + 4:pos + 8], data[pos + 8:pos + 8 + n]
        crc, = struct.unpack(">I", data[pos + 8 + n:pos + 12 + n])
        assert crc == zlib.crc32(t + body) & 0xFFFFFFFF, t
        types.append(t)
        if t == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", body)
        elif t == b"IDAT":
            idat += body
        pos += 12 + n
    assert b"CgBI" not in types and types[0] == b"IHDR" and types[-1] == b"IEND"
    w, h, depth, ct, *_ = ihdr
    bpp = 4 if ct == 6 else 3
    raw = zlib.decompress(idat)  # a normal zlib stream
    stride = w * bpp
    rows = []
    for y in range(h):
        assert raw[y * (stride + 1)] == 0
        rows.append(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
    return w, h, ct, rows


def ipa_with(files: dict[str, bytes], plist_extra: dict, bundle_id="com.example.icon") -> bytes:
    plist = {"CFBundleIdentifier": bundle_id, "CFBundleShortVersionString": "1.0", "CFBundleVersion": "1",
             "CFBundleDisplayName": "Iconic", **plist_extra}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("Payload/Iconic.app/Info.plist", plistlib.dumps(plist, fmt=plistlib.FMT_BINARY))
        z.writestr("Payload/Iconic.app/Iconic", b"\x00bin")
        for name, data in files.items():
            z.writestr(f"Payload/Iconic.app/{name}", data)
    return buf.getvalue()


ICONS_PLIST = {"CFBundleIcons": {"CFBundlePrimaryIcon": {"CFBundleIconFiles": ["AppIcon60x60"], "CFBundleIconName": "AppIcon"}},
               "CFBundleIcons~ipad": {"CFBundlePrimaryIcon": {"CFBundleIconFiles": ["AppIcon60x60", "AppIcon76x76"]}}}


# ------------------------------------------------------------------ CgBI conversion

def test_cgbi_rgba_converted_to_standard_png():
    px = rgba_pixels(13, 11)
    w, h, ct, rows = decode_png(ipa_icon.cgbi_to_png(make_cgbi(px)))
    assert (w, h, ct) == (13, 11, 6)
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[y][x]
            got = tuple(rows[y][x * 4:x * 4 + 4])
            assert got[3] == a
            if a == 0:
                assert got[:3] == (0, 0, 0)
            else:  # premultiplying loses precision; un-premultiplying must land within the rounding error
                tol = 0 if a == 255 else 255 // a + 1
                assert all(abs(gc - oc) <= tol for gc, oc in zip(got[:3], (r, g, b))), (x, y, got, px[y][x])


# rgba_pixels(12, 10) written as a normal PNG, then converted by Xcode's `pngcrush -iphone` (a real CgBI file)
XCODE_CGBI = base64.b64decode(
    "iVBORw0KGgoAAAAEQ2dCSTAAIAIQ80R8AAAADUlIRFIAAAAMAAAACggGAAAAgCy/+gAAAa9JREFU"
    "Lc+xa+JwFADgF+GqLQjKb9RkiprI4XBU7PhKyewmNwjdst6odCjvTc6WkrWgIB1EdJFsbwlaCWS6"
    "xTgJ2kmLcy3NLff9B58GAMkFKP6EI2WgiCZ05QQr3sGQFGjoQEViSDiCNRlQRu2iAPS5B8pkFZpW"
    "W07vG97t56SyN+hYocTveY72BzKyOrrWg2gAAJnCJZrNWzmFH7wL30gVaug0pxKHJkfhNxkFhW7z"
    "XoIwZi1jAZqdkpxmwLvphpRVQqfzLPFsztG0T4Z1hW7nToLZgf3pkrSffyE5eYp33pFUvYjOS1di"
    "b8WRNySjrqH7UpHAS9j31mTXy6gVfwDtzkAqpdBJtyX+2nB0npORukE3HUrwlWf/fCA7pWMv/f+g"
    "cpfo1G4l3n5wtH0jI1dDtzaVYGuyv/0mO6ewV7uXyTZmTemATqsk8RI4WmzI0Evotp4lWM7ZX/TJ"
    "1q+w17qTyfLAg8WStN+vkMRjxdH4SEa1iO5jV4Lxiv3xkOyqhr3HikzGCQ/Ga7qullH79Qco6gMZ"
    "DYXuqC3B04b9/pzsxg32RqFMnvI86B/ouqHj6+hB/gGzNONBAAAAAElFTkSuQmCC")


def test_cgbi_written_by_xcode_pngcrush():
    w, h, ct, rows = decode_png(ipa_icon.to_standard_png(XCODE_CGBI))
    px = rgba_pixels(12, 10)
    assert (w, h, ct) == (12, 10, 6)
    for y in range(h):
        for x in range(w):
            got, (r, g, b, a) = rows[y][x * 4:x * 4 + 4], px[y][x]
            assert got[3] == a
            if a:
                assert max(abs(got[0] - r), abs(got[1] - g), abs(got[2] - b)) <= 255 // a + 1


def test_cgbi_rgb_swaps_channels():
    px = [[(1, 2, 3, 255), (200, 100, 50, 255)], [(9, 8, 7, 255), (0, 0, 255, 255)]]
    _w, _h, ct, rows = decode_png(ipa_icon.cgbi_to_png(make_cgbi(px, color_type=2)))
    assert ct == 2 and rows == [bytes([1, 2, 3, 200, 100, 50]), bytes([9, 8, 7, 0, 0, 255])]


def test_normal_png_kept_as_is():
    png = make_png(4, 3)
    assert ipa_icon.to_standard_png(png) == png
    with pytest.raises(ipa_icon.BadPng):
        ipa_icon.cgbi_to_png(png)


def test_rejects_huge_dimensions_and_bombs():
    with pytest.raises(ipa_icon.BadPng, match="larger"):
        ipa_icon.to_standard_png(make_png(1025, 1))
    big = make_cgbi(rgba_pixels(2, 2))
    big = big.replace(struct.pack(">II", 2, 2), struct.pack(">II", 5000, 5000), 1)  # CRC now wrong; size check first
    with pytest.raises(ipa_icon.BadPng, match="larger"):
        ipa_icon.to_standard_png(big)
    # an IDAT that inflates far beyond what the header promises
    co = zlib.compressobj(9, zlib.DEFLATED, -15)
    bomb = co.compress(b"\x00" * 50_000_000) + co.flush()
    data = (ipa_icon.SIG + _chunk(b"CgBI", b"\x50\x00\x20\x06")
            + _chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 4, 8, 6, 0, 0, 0)) + _chunk(b"IDAT", bomb) + _chunk(b"IEND", b""))
    with pytest.raises(ipa_icon.BadPng, match="wrong size"):
        ipa_icon.to_standard_png(data)
    for junk in (b"", b"GIF89a", ipa_icon.SIG + b"\x00\x00\x00\x0dIHDR"):
        with pytest.raises(ipa_icon.BadPng):
            ipa_icon.to_standard_png(junk)
    with pytest.raises(ipa_icon.BadPng, match="unsupported"):  # interlaced
        ipa_icon.cgbi_to_png(ipa_icon.SIG + _chunk(b"CgBI", b"") + _chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 6, 0, 0, 1)))


# ------------------------------------------------------------------ picking the icon in the IPA

def test_extract_picks_largest_named_icon_and_never_opens_profile(monkeypatch):
    small, large = make_cgbi(rgba_pixels(8, 8)), make_cgbi(rgba_pixels(20, 20))
    ipa = ipa_with({"AppIcon60x60@2x.png": small, "AppIcon76x76@2x~ipad.png": large,
                    "Other@3x.png": make_png(40, 40),               # not named in Info.plist
                    "Sub.bundle/AppIcon60x60@3x.png": make_png(30, 30),  # not directly in the .app
                    "embedded.mobileprovision": b"secret"}, ICONS_PLIST)
    opened = []
    real_open = zipfile.ZipFile.open
    monkeypatch.setattr(zipfile.ZipFile, "open", lambda self, name, *a, **k: (
        opened.append(name.filename if isinstance(name, zipfile.ZipInfo) else name), real_open(self, name, *a, **k))[1])
    w, h, _ct, _rows = decode_png(ipa_icon.extract(io.BytesIO(ipa)))
    assert (w, h) == (20, 20)
    assert not any("mobileprovision" in n or "Other" in n or "Sub.bundle" in n for n in opened)


def test_extract_legacy_keys_and_none_cases():
    png = make_png(57, 57)
    assert ipa_icon.extract(io.BytesIO(ipa_with({"Icon.png": png}, {"CFBundleIconFile": "Icon.png"}))) == png
    assert ipa_icon.extract(io.BytesIO(ipa_with({"icon@2x.png": png}, {"CFBundleIconFiles": ["Icon"]}))) == png
    assert ipa_icon.extract(io.BytesIO(ipa_with({"Icon.png": png}, {}))) is None  # nothing named
    assert ipa_icon.extract(io.BytesIO(ipa_with({"AppIcon60x60@2x.png": b"not a png"}, ICONS_PLIST))) is None
    assert ipa_icon.extract(io.BytesIO(b"not a zip")) is None
    # the biggest is unusable (too large): the next one wins
    assert ipa_icon.extract(io.BytesIO(ipa_with({"AppIcon60x60@3x.png": make_png(2000, 1), "AppIcon60x60@2x.png": png},
                                                ICONS_PLIST))) == png


def test_extract_skips_members_over_the_size_cap(monkeypatch):
    monkeypatch.setattr(ipa_icon, "MAX_MEMBER", 100)
    assert ipa_icon.extract(io.BytesIO(ipa_with({"AppIcon60x60@2x.png": make_png(60, 60, (1, 2, 3, 4)) + b"\x00" * 200},
                                                ICONS_PLIST))) is None


# ------------------------------------------------------------------ wiring: upload, sign

def test_upload_caches_icon_from_ipa(admin_client):
    ipa = ipa_with({"AppIcon60x60@2x.png": make_cgbi(rgba_pixels(12, 12))}, ICONS_PLIST)
    r = admin_client.post("/api/admin/apps/upload", files={"file": ("a.ipa", ipa)}, headers=H)
    assert r.status_code == 201
    app_id = r.json()["app_id"]
    app = next(a for a in admin_client.get("/api/admin/apps").json() if a["id"] == app_id)
    assert app["icon_url"] == f"/api/admin/apps/{app_id}/icon"
    got = admin_client.get(app["icon_url"])
    assert got.status_code == 200 and got.headers["content-type"] == "image/png"
    assert decode_png(got.content)[:2] == (12, 12)


def test_upload_does_not_replace_source_icon(admin_client):
    db = dbm.SessionLocal()
    db.add(m.App(bundle_id="com.example.icon", name="Iconic", icon_url="https://cdn.example.com/i.png"))
    db.commit()
    app_id = db.query(m.App).one().id
    db.close()
    ipa = ipa_with({"AppIcon60x60@2x.png": make_png(8, 8)}, ICONS_PLIST)
    assert admin_client.post("/api/admin/apps/upload", files={"file": ("a.ipa", ipa)}, headers=H).status_code == 201
    assert icons.cached(app_id) is None  # left for the iconURL fetch


def test_download_for_signing_caches_icon_when_source_has_no_icon_url(admin_client, monkeypatch):
    remote = Remote()
    del remote.doc["apps"][0]["iconURL"]
    remote.doc["apps"][0]["bundleIdentifier"] = "com.example.icon"
    remote.ipa = ipa_with({"AppIcon60x60@3x.png": make_cgbi(rgba_pixels(9, 9))}, ICONS_PLIST)
    monkeypatch.setattr(source_sync, "client_factory", lambda: httpx.Client(transport=httpx.MockTransport(remote.handler)))
    sid = add_source(admin_client).json()["id"]
    admin_client.post(f"/api/admin/sources/{sid}/sync", headers=H)
    v = admin_client.get("/api/admin/versions").json()[0]
    assert icons.cached(v["app_id"]) is None
    admin_client.post(f"/api/admin/versions/{v['id']}/sign", headers=H)
    assert jobs.wait_all(20)
    job = admin_client.get("/api/admin/jobs").json()[0]
    assert job["status"] == "succeeded" and "icon taken from the IPA" in job["log"]
    assert icons.cached(v["app_id"])[1] == "image/png"


# ------------------------------------------------------------------ install link needs an approved device

def test_install_link_requires_approved_device(client):
    app_id, _ = seed_published()
    assert client.post(f"/api/apps/{app_id}/install-link", headers=H).status_code == 401
    login(client, "u@example.com")
    r = client.post(f"/api/apps/{app_id}/install-link", headers=H)
    assert r.status_code == 409 and r.json() == {"detail": "no approved device"}
    for status in ("pending", "rejected", "disabled"):
        give_approved_device("u@example.com", status=status)
        assert client.post(f"/api/apps/{app_id}/install-link", headers=H).status_code == 409
    assert client.post(f"/api/apps/{app_id}/install-link").status_code == 403  # CSRF
    give_approved_device("u@example.com")
    assert client.post(f"/api/apps/{app_id}/install-link", headers=H).status_code == 200
    # another user's approved device does not count, and admins are not exempt
    login(client, "admin@example.com", True)
    assert client.post(f"/api/apps/{app_id}/install-link", headers=H).status_code == 409
    assert client.post("/api/apps/9999/install-link", headers=H).status_code == 404  # unknown app first


# ------------------------------------------------------------------ RP-initiated logout

class LogoutOidc(FakeOidc):
    def __init__(self, claims, id_token="idt.payload.sig", meta=None, fail=False):
        super().__init__(claims)
        self.id_token, self.meta, self.fail = id_token, meta, fail

    async def authorize_access_token(self, request):
        return {"userinfo": self.claims, "id_token": self.id_token}

    async def load_server_metadata(self):
        if self.fail:
            raise httpx.ConnectError("down")
        return self.meta if self.meta is not None else {"end_session_endpoint": "https://idp.example.com/end-session/"}


def _oidc(client, monkeypatch, **kw):
    monkeypatch.setenv("OIDC_ISSUER", "https://idp.example.com")
    monkeypatch.setenv("OIDC_CLIENT_ID", "ipa-store")
    fake = LogoutOidc({"sub": "alice", "email": "a@example.com", "email_verified": True}, **kw)
    monkeypatch.setattr(auth, "get_client", lambda: fake)
    assert client.get("/auth/callback").status_code == 302
    return client.post("/auth/logout", headers=H)


def test_logout_returns_idp_end_session_url(client, monkeypatch):
    r = _oidc(client, monkeypatch)
    assert r.status_code == 200
    u = urlsplit(r.json()["redirect"])
    assert (u.scheme, u.netloc, u.path) == ("https", "idp.example.com", "/end-session/")
    assert parse_qs(u.query) == {"post_logout_redirect_uri": ["https://store.example.com/"], "client_id": ["ipa-store"],
                                 "id_token_hint": ["idt.payload.sig"]}
    assert client.get("/api/me").status_code == 401
    # a second logout (no session) has nothing to end
    assert client.post("/auth/logout", headers=H).json() == {"redirect": None}


def test_logout_keeps_existing_query_and_omits_large_id_token(client, monkeypatch):
    r = _oidc(client, monkeypatch, id_token="x" * 3000,
              meta={"end_session_endpoint": "https://idp.example.com/logout?realm=a"})
    q = parse_qs(urlsplit(r.json()["redirect"]).query)
    assert q["realm"] == ["a"] and q["client_id"] == ["ipa-store"] and "id_token_hint" not in q


@pytest.mark.parametrize("meta,kw", [
    ({}, {}),                                                           # IdP has no end_session_endpoint
    ({"end_session_endpoint": "javascript:alert(1)"}, {}),
    ({"end_session_endpoint": "//evil.example/x"}, {}),
    ({"end_session_endpoint": "http://idp.example.com/end"}, {}),       # http with an https issuer
    ({"end_session_endpoint": "https://idp.example.com/e\nx"}, {}),
    (None, {"fail": True}),                                             # discovery fails: logout still works
])
def test_logout_without_usable_endpoint_returns_null(client, monkeypatch, meta, kw):
    r = _oidc(client, monkeypatch, meta=meta, **kw)
    assert r.status_code == 200 and r.json() == {"redirect": None}
    assert client.get("/api/me").status_code == 401


def test_rp_logout_can_be_turned_off(client, monkeypatch):
    monkeypatch.setenv("OIDC_RP_LOGOUT", "0")
    assert _oidc(client, monkeypatch).json() == {"redirect": None}


def test_session_cookie_stays_small_with_id_token(client, monkeypatch):
    monkeypatch.setenv("OIDC_ISSUER", "https://idp.example.com")
    monkeypatch.setenv("OIDC_CLIENT_ID", "ipa-store")
    fake = LogoutOidc({"sub": "bob"}, id_token="y" * auth.MAX_ID_TOKEN_IN_SESSION)
    monkeypatch.setattr(auth, "get_client", lambda: fake)
    r = client.get("/auth/callback")
    cookie = next(v for k, v in r.headers.multi_items() if k == "set-cookie")
    assert len(cookie) < 4000

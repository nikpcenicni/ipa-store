#!/usr/bin/env python3
"""Fills an empty dev store (ALLOW_DEV_LOGIN=1, fake zsign) with made-up apps, people, devices, reviews and reports.

  seed-store.py http://localhost:8000
Standard library only. Used by ui-tests.sh and handy when running the app from Xcode.
"""
import http.cookiejar
import io
import json
import plistlib
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
import zlib

BASE = sys.argv[1].rstrip("/")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


class Client:
    def __init__(self, email, admin=False):
        self.http = urllib.request.build_opener(NoRedirect, urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.call("GET", f"/auth/dev-login?{urllib.parse.urlencode({'email': email, 'admin': int(admin)})}")

    def call(self, method, path, body=None, ctype="application/json"):
        data = json.dumps(body).encode() if isinstance(body, dict) else body
        req = urllib.request.Request(BASE + path, data=data, method=method,
                                     headers={"X-Requested-With": "ipa-store", "Content-Type": ctype})
        try:
            raw = self.http.open(req).read()
        except urllib.error.HTTPError as e:
            if e.code in (301, 302):
                return None
            raise SystemExit(f"{method} {path}: {e.code} {e.read().decode()}")
        try:
            return json.loads(raw)
        except ValueError:
            return raw

    def register(self, udid, name, model, build):
        profile = plistlib.loads(self.call("GET", "/register/profile"))
        url = urllib.parse.urlsplit(profile["PayloadContent"]["URL"])
        self.call("POST", f"{url.path}?{url.query}", plistlib.dumps(
            {"UDID": udid, "DEVICE_NAME": name, "PRODUCT": model, "VERSION": build}), "application/octet-stream")


def icon(top, bottom, size=180):
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    rows = b""
    for y in range(size):
        row = b"\0"
        for x in range(size):
            inside = (x - size / 2) ** 2 + (y - size / 2) ** 2 < (size * 0.24) ** 2
            row += bytes([255] * 3) if inside else bytes(round(a + (b - a) * y / size) for a, b in zip(top, bottom))
        rows += row
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def ipa(name, bundle, version, colors):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("Payload/A.app/Info.plist", plistlib.dumps({
            "CFBundleIdentifier": bundle, "CFBundleDisplayName": name, "CFBundleShortVersionString": version, "CFBundleVersion": "1",
            "CFBundleExecutable": "A", "CFBundleIcons": {"CFBundlePrimaryIcon": {"CFBundleIconFiles": ["AppIcon60x60"]}}}))
        z.writestr("Payload/A.app/A", b"\0" * 16)
        z.writestr("Payload/A.app/AppIcon60x60@3x.png", icon(*colors))
    return buf.getvalue()


APPS = [
    ("Pocket Notes", "com.example.notes", "2.4.1", "utilities", ((255, 196, 60), (240, 130, 30))),
    ("Trail Map", "com.example.trail", "1.9.0", "lifestyle", ((110, 200, 120), (30, 130, 90))),
    ("Block Drop", "com.example.blocks", "3.0.2", "games", ((190, 120, 255), (100, 50, 200))),
    ("Star Runner", "com.example.runner", "1.2.0", "games", ((255, 110, 130), (190, 30, 90))),
    ("Lens Lab", "com.example.lens", "5.1.0", "photo-video", ((90, 200, 230), (20, 110, 190))),
    ("Repo Reader", "com.example.repo", "0.9.4", "developer", ((120, 130, 150), (50, 55, 70))),
]


def main():
    admin = Client("admin@example.com", True)
    sam, robin, kim = Client("sam@example.com"), Client("robin@example.com"), Client("kim@example.com")
    admin.register("00008120-000A1B2C3D4E5F60", "Admin’s iPhone", "iPhone16,1", "22C152")
    sam.register("00008130-001122334455667E", "Sam’s iPhone", "iPhone15,4", "22C152")
    sam.register("00008112-00AABBCCDDEEFF01", "Sam’s iPad", "iPad14,8", "22C152")
    # no model, like devices imported from Apple: the app has to ask which one it runs on
    kim.register("00008150-00112233445566A1", "Kim’s work device", "", "")
    kim.register("00008150-00112233445566B2", "Kim’s own device", "", "")
    for d in admin.call("GET", "/api/admin/devices")["devices"]:
        admin.call("POST", f"/api/admin/devices/{d['id']}/approve")
    robin.register("00008140-0099887766554433", "Robin’s iPhone", "iPhone17,3", "22C152")

    def upload(name, bundle, version, colors):
        b = uuid.uuid4().hex
        body = (f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="a.ipa"\r\n\r\n'.encode()
                + ipa(name, bundle, version, colors) + f"\r\n--{b}--\r\n".encode())
        return admin.call("POST", "/api/admin/apps/upload", body, f"multipart/form-data; boundary={b}")

    ids = {}
    for name, bundle, version, category, colors in APPS:
        v = upload(name, bundle, version, colors)
        ids[name] = v["app_id"]
        admin.call("PATCH", f"/api/admin/apps/{v['app_id']}", {"category": category})
        job = admin.call("POST", f"/api/admin/versions/{v['id']}/sign")["job_id"]
        while (state := admin.call("GET", f"/api/admin/jobs/{job}"))["status"] in ("queued", "running"):
            time.sleep(0.05)
        assert state["status"] == "succeeded", state
        admin.call("POST", f"/api/admin/versions/{v['id']}/publish")
    admin.call("PATCH", f"/api/admin/apps/{ids['Lens Lab']}", {"replaces_app": "Lens Lab"})
    upload("Trail Map", "com.example.trail", "2.0.0", APPS[1][4])  # waits to be signed

    for who, name, rating, text in ((robin, "Pocket Notes", 5, "Quick, and it syncs without fuss."), (kim, "Pocket Notes", 4, "Would like folders."),
                                    (kim, "Block Drop", 5, None), (robin, "Trail Map", 3, "Maps load slowly on mobile data."),
                                    (sam, "Lens Lab", 4, None)):
        who.call("PUT", f"/api/apps/{ids[name]}/review", {"rating": rating, "text": text})
    kim.call("POST", f"/api/apps/{ids['Star Runner']}/reports", {"kind": "crashes", "text": "Closes right after the title screen."})
    print(f"seeded {BASE}: {len(APPS)} apps")


main()

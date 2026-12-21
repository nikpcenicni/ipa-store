#!/usr/bin/env python3
"""Write a sample AltStore source JSON (and optionally a tiny dummy .ipa, with a CgBI app icon) for source-sync testing.

  make-test-source.py --out-dir /tmp/src --base-url http://localhost:9999 --version 1.0 [--ipa]
Serve the dir with `python3 -m http.server 9999 -d /tmp/src` and add
http://localhost:9999/source.json (host must be in SOURCE_ALLOWED_HOSTS, and SOURCE_ALLOW_HTTP=1).
"""
import argparse
import json
import os
import plistlib
import struct
import zipfile
import zlib
from datetime import date


def _chunk(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)


def cgbi_icon(size=60):
    """A small icon in Apple's CgBI PNG variant (as Xcode writes it): BGRA, premultiplied, raw deflate."""
    rows = b""
    for y in range(size):
        rows += b"\0" + b"".join(bytes([200, 120 + y, 40 + x, 255]) for x in range(size))  # B, G, R, A
    co = zlib.compressobj(9, zlib.DEFLATED, -15)
    idat = co.compress(rows) + co.flush()
    return (b"\x89PNG\r\n\x1a\n" + _chunk(b"CgBI", b"\x50\x00\x20\x06")
            + _chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + _chunk(b"IDAT", idat) + _chunk(b"IEND", b""))


def make_ipa(path, version):
    info = {"CFBundleIdentifier": "com.example.test", "CFBundleName": "Test",
            "CFBundleDisplayName": "Test App", "CFBundleShortVersionString": version,
            "CFBundleVersion": "1",
            "CFBundleIcons": {"CFBundlePrimaryIcon": {"CFBundleIconFiles": ["AppIcon60x60"]}}}
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("Payload/Test.app/Info.plist", plistlib.dumps(info))
        z.writestr("Payload/Test.app/Test", b"\0" * 16)
        z.writestr("Payload/Test.app/AppIcon60x60@2x.png", cgbi_icon())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=".")
    ap.add_argument("--base-url", default="http://localhost:9999")
    ap.add_argument("--version", default="1.0")
    ap.add_argument("--ipa", action="store_true", help="also write Test-<version>.ipa")
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    ipa_name = f"Test-{a.version}.ipa"
    if a.ipa:
        make_ipa(os.path.join(a.out_dir, ipa_name), a.version)
    src = {
        "name": "Test Source", "identifier": "com.example.testsource",
        "apps": [{
            "name": "Test App", "bundleIdentifier": "com.example.test",
            "developerName": "Example", "subtitle": "Test",
            "localizedDescription": "Dummy app for source sync tests",
            "iconURL": f"{a.base_url}/icon.png",
            "versions": [{
                "version": a.version, "date": date.today().isoformat(),
                "downloadURL": f"{a.base_url}/{ipa_name}", "size": 1024,
            }],
            # legacy AltStore fields for older parsers
            "version": a.version, "versionDate": date.today().isoformat(),
            "downloadURL": f"{a.base_url}/{ipa_name}", "size": 1024,
        }],
    }
    p = os.path.join(a.out_dir, "source.json")
    with open(p, "w") as f:
        json.dump(src, f, indent=2)
    print(p)


if __name__ == "__main__":
    main()

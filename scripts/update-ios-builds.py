#!/usr/bin/env python3
"""Regenerate backend/app/data/ios_builds.json: iOS/iPadOS build number -> version.

The enrollment payload reports the build (for example 22C152), not the version (18.2). The store maps one to the other
with this table. The data comes from the public ipsw.me API (every IPSW Apple published for iPhone, iPad and iPod touch).
Builds only shipped over the air are not in it; the UI shows the raw build for those.

Run before a release:  python3 scripts/update-ios-builds.py
"""
import json
import pathlib
import sys
import time
import urllib.request

API = "https://api.ipsw.me/v4"
OUT = pathlib.Path(__file__).resolve().parent.parent / "backend" / "app" / "data" / "ios_builds.json"
FAMILIES = ("iPhone", "iPad", "iPod")


def get(path: str):
    req = urllib.request.Request(API + path, headers={"Accept": "application/json", "User-Agent": "ipa-store-build-table"})
    with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310 (fixed https host)
        return json.load(r)


def main() -> int:
    ids = [d["identifier"] for d in get("/devices") if d["identifier"].startswith(FAMILIES)]
    builds: dict[str, str] = {}
    for i, ident in enumerate(ids, 1):
        for fw in get(f"/device/{ident}?type=ipsw").get("firmwares", []):
            build, version = str(fw.get("buildid", "")).strip(), str(fw.get("version", "")).strip()
            if build and version:
                old = builds.setdefault(build, version)
                if old != version:
                    print(f"warning: {build} is both {old} and {version}; keeping {old}", file=sys.stderr)
        if i % 25 == 0:
            print(f"{i}/{len(ids)} devices", file=sys.stderr)
        time.sleep(0.1)
    if len(builds) < 100:
        print(f"only {len(builds)} builds found; not writing", file=sys.stderr)
        return 1
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(dict(sorted(builds.items())), indent=0, sort_keys=True) + "\n")
    print(f"wrote {len(builds)} builds to {OUT.relative_to(OUT.parents[3])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

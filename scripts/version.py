#!/usr/bin/env python3
"""Single source of truth for the release version (the VERSION file) and the files that must match it.

  scripts/version.py current                 print VERSION
  scripts/version.py check [--tag vX.Y.Z]    every versioned file agrees with VERSION (and the tag, if given)
  scripts/version.py next                    suggest the next version from CHANGELOG.md [Unreleased]
  scripts/version.py bump <major|minor|patch|auto|X.Y.Z[-pre]> [--date YYYY-MM-DD]
                                             write the new version everywhere and date the changelog section
  scripts/version.py notes [X.Y.Z]           print the CHANGELOG section for a version (release notes)

Standard library only. See CONTRIBUTING.md › Versioning for the rules this encodes.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION_FILE = ROOT / "VERSION"
CHART = ROOT / "deploy/helm/ipa-store/Chart.yaml"
PACKAGE = ROOT / "frontend/package.json"
LOCK = ROOT / "frontend/package-lock.json"
CHANGELOG = ROOT / "CHANGELOG.md"

# semver.org regex (no leading "v")
SEMVER = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-((?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*))?"
    r"(?:\+([0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*))?$")
UNRELEASED = "## [Unreleased]"
BREAKING = re.compile(r"\*\*breaking\*\*", re.I)


class VersionError(Exception):
    pass


def parse(v: str) -> tuple[int, int, int, str]:
    m = SEMVER.match(v)
    if not m:
        raise VersionError(f"not a semantic version: {v!r}")
    return int(m[1]), int(m[2]), int(m[3]), m[4] or ""


def read_version() -> str:
    v = VERSION_FILE.read_text().strip()
    parse(v)
    return v


def chart_fields(text: str) -> dict[str, str]:
    out = {}
    for key in ("version", "appVersion"):
        m = re.search(rf'^{key}:\s*"?([^"\s]+)"?\s*$', text, re.M)
        out[key] = m[1] if m else ""
    return out


def found_versions() -> dict[str, str]:
    c = chart_fields(CHART.read_text())
    lock = json.loads(LOCK.read_text())
    return {
        "VERSION": read_version(),
        "Chart.yaml version": c["version"],
        "Chart.yaml appVersion": c["appVersion"],
        "frontend/package.json": json.loads(PACKAGE.read_text())["version"],
        "frontend/package-lock.json": lock["version"],
        "frontend/package-lock.json packages[\"\"]": lock["packages"][""]["version"],
    }


def check(tag: str | None = None) -> list[str]:
    found = found_versions()
    want = found["VERSION"]
    problems = [f"{k} is {v!r}, VERSION is {want!r}" for k, v in found.items() if v != want]
    if tag is not None:
        if tag != f"v{want}":
            problems.append(f"tag {tag!r} does not match VERSION (expected 'v{want}')")
        if not changelog_section(want):
            problems.append(f"CHANGELOG.md has no '## [{want}]' section")
    return problems


def unreleased_body(text: str) -> str:
    start = text.find(UNRELEASED)
    if start < 0:
        raise VersionError("CHANGELOG.md has no '## [Unreleased]' section")
    rest = text[start + len(UNRELEASED):]
    m = re.search(r"^## \[|^\[[^\]]+\]: ", rest, re.M)  # next section, or the link references
    return rest[: m.start()] if m else rest


def suggest(current: str, changelog_text: str) -> tuple[str, str]:
    """(part, reason): breaking → major (minor while 0.x), Added/Changed/Deprecated/Removed → minor, else patch."""
    body = unreleased_body(changelog_text)
    headings = {name.lower() for name, block in re.findall(r"^### (\w+)[^\n]*\n(.*?)(?=^### |\Z)", body, re.M | re.S)
                if re.search(r"^\s*- ", block, re.M)}
    major = parse(current)[0]
    if BREAKING.search(body) or "removed" in headings:
        return ("minor", "breaking change while < 1.0.0") if major == 0 else ("major", "breaking change")
    if headings & {"added", "changed", "deprecated"}:
        return "minor", "new or changed behaviour"
    if headings & {"fixed", "security"}:
        return "patch", "fixes only"
    raise VersionError("[Unreleased] has no entries: nothing to release")


def sort_key(v: str):
    ma, mi, pa, pre = parse(v)
    ids = tuple((0, int(x), "") if x.isdigit() else (1, 0, x) for x in pre.split(".")) if pre else ()
    return (ma, mi, pa, 0 if pre else 1, ids)


def bumped(current: str, part: str) -> str:
    ma, mi, pa, pre = parse(current)
    if part == "major":
        return f"{ma + 1}.0.0"
    if part == "minor":
        return f"{ma}.{mi + 1}.0"
    if part == "patch":
        # 1.2.3-rc.1 → 1.2.3 (finish the pre-release); 1.2.3 → 1.2.4
        return f"{ma}.{mi}.{pa}" if pre else f"{ma}.{mi}.{pa + 1}"
    raise VersionError(f"unknown part {part!r}")


def changelog_section(version: str, text: str | None = None) -> str:
    text = CHANGELOG.read_text() if text is None else text
    m = re.search(rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|^\[[^\]]+\]:|\Z)", text, re.M | re.S)
    return m[1].strip() if m else ""


def release_changelog(text: str, old: str, new: str, date: str, repo_url: str) -> str:
    body = unreleased_body(text)
    # drop empty "### Heading" blocks so the released section only lists what changed
    kept = re.sub(r"^### \w+\s*\n(?=\s*(?:^### |\Z))", "", body.strip() + "\n", flags=re.M).strip()
    if not parse(new)[3]:
        # a final release collects the entries of its own pre-releases (1.0.0-rc.1, -rc.2 → 1.0.0)
        pres = re.findall(rf"^## \[({re.escape(new)}-[^\]]+)\]", text, re.M)
        kept = merge_sections([kept] + [changelog_section(v, text) for v in pres])
    if not kept:
        raise VersionError("[Unreleased] is empty: write the changelog entries first")
    head, tail = text.split(UNRELEASED, 1)
    tail = tail[len(body):]
    new_text = f"{head}{UNRELEASED}\n\n## [{new}] - {date}\n\n{kept}\n\n{tail.lstrip()}"
    # compare links at the bottom (Keep a Changelog style)
    links = re.compile(r"^\[Unreleased\]: .*$", re.M)
    unrel = f"[Unreleased]: {repo_url}/compare/v{new}...HEAD"
    prev = f"[{new}]: {repo_url}/compare/v{old}...v{new}" if old != "0.0.0" else f"[{new}]: {repo_url}/releases/tag/v{new}"
    if links.search(new_text):
        new_text = links.sub(unrel + "\n" + prev, new_text, count=1)
    else:
        new_text = new_text.rstrip() + f"\n\n{unrel}\n{prev}\n"
    return new_text


def merge_sections(bodies: list[str]) -> str:
    """Merge '### Heading' bullet lists from several sections, keeping Keep a Changelog's heading order."""
    order = ["Added", "Changed", "Deprecated", "Removed", "Fixed", "Security"]
    merged: dict[str, list[str]] = {}
    for body in bodies:
        for name, block in re.findall(r"^### (\w+)[^\n]*\n(.*?)(?=^### |\Z)", body or "", re.M | re.S):
            block = block.strip()
            if block:
                merged.setdefault(name, []).append(block)
    names = [n for n in order if n in merged] + [n for n in merged if n not in order]
    return "\n\n".join(f"### {n}\n" + "\n".join(merged[n]) for n in names)


def write_version(new: str) -> None:
    VERSION_FILE.write_text(new + "\n")
    chart = CHART.read_text()
    chart = re.sub(r"^version:.*$", f"version: {new}", chart, count=1, flags=re.M)
    chart = re.sub(r"^appVersion:.*$", f'appVersion: "{new}"', chart, count=1, flags=re.M)
    CHART.write_text(chart)
    for path, setters in ((PACKAGE, [("version",)]), (LOCK, [("version",), ("packages", "", "version")])):
        data = json.loads(path.read_text())
        for keys in setters:
            obj = data
            for k in keys[:-1]:
                obj = obj[k]
            obj[keys[-1]] = new
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def repo_url() -> str:
    m = re.search(r"^sources:\s*\n\s*-\s*(\S+)", CHART.read_text(), re.M)
    return m[1].rstrip("/") if m else "https://github.com/OWNER/ipa-store"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("current")
    c = sub.add_parser("check")
    c.add_argument("--tag")
    sub.add_parser("next")
    b = sub.add_parser("bump")
    b.add_argument("to")
    b.add_argument("--date", default=dt.date.today().isoformat())
    n = sub.add_parser("notes")
    n.add_argument("version", nargs="?")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "current":
            print(read_version())
        elif a.cmd == "check":
            problems = check(a.tag)
            for p in problems:
                print(f"version mismatch: {p}", file=sys.stderr)
            if problems:
                return 1
            print(f"ok: {read_version()}")
        elif a.cmd == "next":
            cur = read_version()
            part, why = suggest(cur, CHANGELOG.read_text())
            print(f"{bumped(cur, part)}  ({part}: {why})")
        elif a.cmd == "bump":
            cur = read_version()
            if problems := check():
                raise VersionError("files disagree before bumping: " + "; ".join(problems))
            text = CHANGELOG.read_text()
            if a.to == "auto":
                new = bumped(cur, suggest(cur, text)[0])
            elif a.to in ("major", "minor", "patch"):
                new = bumped(cur, a.to)
            else:
                new = a.to.removeprefix("v")
                parse(new)
            if sort_key(new) <= sort_key(cur):
                raise VersionError(f"{new} is not newer than {cur}")
            CHANGELOG.write_text(release_changelog(text, cur, new, a.date, repo_url()))
            write_version(new)
            print(new)
        elif a.cmd == "notes":
            v = (a.version or read_version()).removeprefix("v")
            body = changelog_section(v)
            if not body:
                raise VersionError(f"CHANGELOG.md has no '## [{v}]' section")
            print(body)
    except VersionError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

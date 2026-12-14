#!/usr/bin/env python3
"""Validate an Apple Developer Portal batch device import file (apple-devices.txt)."""
import argparse
import re
import sys

HEADER = ["Device ID", "Device Name", "Device Platform"]
UDID_NEW = re.compile(r"^[0-9A-F]{8}-[0-9A-F]{16}$", re.I)
UDID_OLD = re.compile(r"^[0-9a-f]{40}$", re.I)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("file")
    ap.add_argument("--allow-csv", action="store_true",
                    help="also accept comma-separated 'Device ID,Device Name'")
    a = ap.parse_args()
    try:
        raw = open(a.file, "rb").read()
    except OSError as e:
        print(f"ERROR: {e}")
        return 1
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        print("ERROR: file is not valid UTF-8")
        return 1
    lines = text.replace("\r\n", "\n").split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    errors, warns = [], []
    if not lines:
        print("ERROR: file is empty")
        return 1
    csv_mode = False
    head = lines[0]
    if head.split("\t") == HEADER:
        sep, ncols = "\t", 3
    elif a.allow_csv and head.split(",") == HEADER[:2]:
        sep, ncols, csv_mode = ",", 2, True
    else:
        print(f"ERROR: line 1: header must be exactly {HEADER!r} separated by tabs")
        return 1
    seen = {}
    rows = 0
    for n, line in enumerate(lines[1:], start=2):
        if not line.strip():
            errors.append(f"line {n}: blank line")
            continue
        parts = line.split(sep)
        if len(parts) != ncols:
            errors.append(f"line {n}: expected {ncols} columns, got {len(parts)}")
            continue
        rows += 1
        udid, name = parts[0], parts[1]
        if not (UDID_NEW.match(udid) or UDID_OLD.match(udid)):
            errors.append(f"line {n}: invalid UDID {udid!r}")
        if not name.strip():
            errors.append(f"line {n}: empty device name")
        elif len(name) > 50:
            errors.append(f"line {n}: device name longer than 50 chars ({len(name)})")
        if not csv_mode and parts[2] != "ios":
            errors.append(f"line {n}: platform must be 'ios', got {parts[2]!r}")
        key = udid.upper()
        if key in seen:
            errors.append(f"line {n}: duplicate UDID {udid} (first on line {seen[key]})")
        else:
            seen[key] = n
    if rows > 100:
        warns.append(f"{rows} rows: Apple allows only 100 devices per type per membership year")
    for w in warns:
        print("WARN:", w)
    for e in errors:
        print("ERROR:", e)
    if errors:
        print(f"FAIL: {len(errors)} error(s)")
        return 1
    print(f"OK: {rows} device(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

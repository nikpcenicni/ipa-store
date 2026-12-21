#!/usr/bin/env bash
# Fake zsign for local dev/tests. Usage mimics: zsign -f -k P12 -m PROV [-b ID] [-e ENTS] -o OUT INPUT
# (the store passes the p12 password in ZSIGN_P12_PASSWORD, never as -p; this fake ignores it).
# Only checks that cert files exist (never reads them); copies INPUT to OUT.
set -euo pipefail
out="" ; k="" ; m="" ; input=""
while [ $# -gt 0 ]; do
  case "$1" in
    -o) out="$2"; shift 2 ;;
    -k) k="$2"; shift 2 ;;
    -m) m="$2"; shift 2 ;;
    -p|-z|-b|-n|-c|-e|-r|-t) shift 2 ;;
    -*) shift ;;
    *) input="$1"; shift ;;
  esac
done
[ -n "$out" ] && [ -n "$input" ] || { echo "fake-zsign: need -o OUT and INPUT" >&2; exit 2; }
[ -f "$input" ] || { echo "fake-zsign: input not found: $input" >&2; exit 1; }
[ -z "$k" ] || [ -e "$k" ] || { echo "fake-zsign: p12 path does not exist: $k" >&2; exit 1; }
[ -z "$m" ] || [ -e "$m" ] || { echo "fake-zsign: provisioning profile path does not exist: $m" >&2; exit 1; }
cp -- "$input" "$out"
echo "fake-zsign: signed (fake) $input -> $out"

#!/usr/bin/env bash
# Smoke test against a running stack. Needs ALLOW_DEV_LOGIN=1 on the backend.
# Usage: BASE_URL=http://localhost:8080 scripts/smoke.sh   (optional SMOKE_IPA=/path/app.ipa)
set -euo pipefail

BASE_URL="${BASE_URL:-http://localhost:8080}"
BASE_URL="${BASE_URL%/}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
JAR="$TMP/jar"
H=(-H "X-Requested-With: ipa-store")
FAILS=0

pass() { echo "PASS: $1"; }
fail() { echo "FAIL: $1"; FAILS=$((FAILS + 1)); }
check() { # name, command...
  local name="$1"; shift
  if "$@" >/dev/null 2>&1; then pass "$name"; else fail "$name"; fi
}
code() { curl -s -o /dev/null -w '%{http_code}' "$@" || echo 000; }

echo "Smoke testing $BASE_URL"

[ "$(code "$BASE_URL/healthz")" = 200 ] && pass "healthz 200" || fail "healthz 200"

curl -s "$BASE_URL/metrics" -o "$TMP/metrics" || true
grep -q 'ipa_store_' "$TMP/metrics" && pass "metrics contains ipa_store_" || fail "metrics contains ipa_store_"

[ "$(code "$BASE_URL/api/me")" = 401 ] && pass "/api/me unauthenticated -> 401" || fail "/api/me unauthenticated -> 401"

curl -s -c "$JAR" -b "$JAR" -o /dev/null "$BASE_URL/auth/dev-login?email=smoke@example.com&admin=1" || true
ME="$(curl -s -b "$JAR" -c "$JAR" "$BASE_URL/api/me" || true)"
echo "$ME" | python3 -c 'import sys,json; sys.exit(0 if json.load(sys.stdin).get("is_admin") is True else 1)' 2>/dev/null \
  && pass "dev-login -> /api/me is_admin" || { fail "dev-login -> /api/me is_admin (is ALLOW_DEV_LOGIN=1?)"; }

# --- registration profile ---
curl -s -b "$JAR" -c "$JAR" -D "$TMP/prof.h" -o "$TMP/prof.mobileconfig" "$BASE_URL/register/profile" || true
grep -qi '^content-type: *application/x-apple-aspen-config' "$TMP/prof.h" \
  && pass "profile content-type" || fail "profile content-type"
TOKEN_URL="$(python3 - "$TMP/prof.mobileconfig" <<'PY' 2>/dev/null || true
import plistlib, sys
d = plistlib.load(open(sys.argv[1], "rb"))
u = d["PayloadContent"]["URL"]
assert "/register/udid?token=" in u
print(u)
PY
)"
[ -n "$TOKEN_URL" ] && pass "profile is plist with /register/udid?token=" || fail "profile is plist with /register/udid?token="

# --- fake UDID callback ---
if [ -n "$TOKEN_URL" ]; then
  TOKEN="${TOKEN_URL##*token=}"
  python3 - "$TMP/udid.bin" <<'PY'
import sys
xml = b'''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>UDID</key><string>00008030-001A2B3C4D5E802E</string>
<key>PRODUCT</key><string>iPhone14,2</string>
<key>VERSION</key><string>21A329</string>
<key>DEVICE_NAME</key><string>Smoke iPhone</string>
</dict></plist>'''
open(sys.argv[1], "wb").write(b"\x30\x82\x01\x00\xff\xfe" + xml + b"\x00\x01\x02junk")
PY
  C="$(code -X POST --data-binary @"$TMP/udid.bin" -H 'Content-Type: application/pkcs7-signature' "$BASE_URL/register/udid?token=$TOKEN")"
  [ "$C" = 301 ] && pass "UDID callback -> 301" || fail "UDID callback -> 301 (got $C)"
else
  fail "UDID callback skipped (no token)"
fi

# --- admin device list / approve ---
curl -s -b "$JAR" "$BASE_URL/api/admin/devices" -o "$TMP/devs.json" || true
DEV_ID="$(python3 - "$TMP/devs.json" <<'PY' 2>/dev/null || true
import json, sys
for d in json.load(open(sys.argv[1]))["devices"]:
    if d["udid"].upper() == "00008030-001A2B3C4D5E802E":
        print(d["id"], d["status"]); break
PY
)"
DEV_STATUS="${DEV_ID#* }"; DEV_ID="${DEV_ID%% *}"
if [ -n "$DEV_ID" ]; then
  if [ "$DEV_STATUS" = pending ] || [ "$DEV_STATUS" = approved ]; then pass "device listed ($DEV_STATUS)"; else fail "device listed as pending (got $DEV_STATUS)"; fi
  C="$(code -X POST -b "$JAR" "${H[@]}" "$BASE_URL/api/admin/devices/$DEV_ID/approve")"
  [ "$C" = 202 ] && pass "approve -> 202" || fail "approve -> 202 (got $C)"
else
  fail "device listed as pending"; fail "approve -> 202 (no device)"
fi

curl -s -b "$JAR" -o "$TMP/export.txt" "$BASE_URL/api/admin/devices/export.txt" || true
grep -q '00008030-001A2B3C4D5E802E' "$TMP/export.txt" && pass "export contains device" || fail "export contains device"
python3 "$HERE/validate-udid-csv.py" "$TMP/export.txt" >/dev/null && pass "export validates" || fail "export validates"

C="$(code "$BASE_URL/manifest/1.plist?t=bogus")"
{ [ "$C" = 403 ] || [ "$C" = 404 ]; } && pass "bogus manifest token -> $C" || fail "bogus manifest token -> 403/404 (got $C)"

C="$(code -I "$BASE_URL/ipas/1.ipa?t=bogus")"
[ "$C" = 403 ] && pass "HEAD bogus IPA token -> 403 (not 405)" || fail "HEAD bogus IPA token -> 403 (got $C)"

C="$(code -b "$JAR" "$BASE_URL/api/apps/999999/icon")"
[ "$C" = 404 ] && pass "icon of unknown app -> 404" || fail "icon of unknown app -> 404 (got $C)"

C="$(code -X POST -b "$JAR" "${H[@]}" "$BASE_URL/api/admin/resign-all")"
[ "$C" = 202 ] && pass "resign-all -> 202" || fail "resign-all -> 202 (got $C)"

# --- admin overview endpoints ---
curl -s -b "$JAR" "$BASE_URL/api/admin/users" | python3 -c 'import json,sys;u=json.load(sys.stdin);assert isinstance(u,list) and all("devices" in x for x in u)' 2>/dev/null \
  && pass "admin users list" || fail "admin users list"
curl -s -b "$JAR" "$BASE_URL/api/admin/apps" | python3 -c 'import json,sys;a=json.load(sys.stdin);assert isinstance(a,list) and all("versions" in x and "signing_bundle_id" in x and "resign_needed" in x for x in a)' 2>/dev/null \
  && pass "admin apps list" || fail "admin apps list"
curl -s -b "$JAR" "$BASE_URL/api/admin/reports?status=open" | python3 -c 'import json,sys;assert isinstance(json.load(sys.stdin),list)' 2>/dev/null \
  && pass "admin reports list" || fail "admin reports list"
curl -s -b "$JAR" "$BASE_URL/api/admin/audit?action=device.approve&actor=smoke@example.com&limit=5" \
  | python3 -c 'import json,sys;d=json.load(sys.stdin);assert d["items"] and all(e["action"]=="device.approve" and e["actor_email"]=="smoke@example.com" for e in d["items"]) and "next_before" in d' 2>/dev/null \
  && pass "audit list shows the approval" || fail "audit list shows the approval"
curl -s -b "$JAR" -D "$TMP/audit.h" -o "$TMP/audit.csv" "$BASE_URL/api/admin/audit.csv?action=device." || true
grep -qi '^content-type: *text/csv' "$TMP/audit.h" && head -1 "$TMP/audit.csv" | grep -q '^"id","created_at","actor_email"' \
  && grep -q 'device.approve' "$TMP/audit.csv" && pass "audit CSV export" || fail "audit CSV export"
C="$(code -b "$JAR" "$BASE_URL/api/admin/audit?since=not-a-date")"
[ "$C" = 400 ] && pass "audit bad date -> 400" || fail "audit bad date -> 400 (got $C)"
C="$(code -X PATCH -b "$JAR" "${H[@]}" -H 'Content-Type: application/json' -d '{"category":"weather"}' "$BASE_URL/api/admin/apps/999999")"
[ "$C" = 404 ] && pass "PATCH category of unknown app -> 404" || fail "PATCH category of unknown app -> 404 (got $C)"
C="$(code -X PATCH -b "$JAR" "${H[@]}" -H 'Content-Type: application/json' -d '{"replaces_app":null}' "$BASE_URL/api/admin/apps/999999")"
[ "$C" = 404 ] && pass "PATCH unknown app -> 404" || fail "PATCH unknown app -> 404 (got $C)"
C="$(code -X PATCH -b "$JAR" "${H[@]}" -H 'Content-Type: application/json' -d '{"signing_bundle_id":"com.example.x"}' "$BASE_URL/api/admin/apps/999999")"
[ "$C" = 404 ] && pass "PATCH signing_bundle_id of unknown app -> 404" || fail "PATCH signing_bundle_id of unknown app -> 404 (got $C)"
C="$(code -X POST -b "$JAR" "${H[@]}" -H 'Content-Type: application/json' -d '{"kind":"github","url":"not a repo"}' "$BASE_URL/api/admin/sources")"
[ "$C" = 400 ] && pass "invalid GitHub source -> 400" || fail "invalid GitHub source -> 400 (got $C)"
C="$(code -X PATCH -b "$JAR" "${H[@]}" -H 'Content-Type: application/json' -d '{"auto_sign":true}' "$BASE_URL/api/admin/sources/999999")"
[ "$C" = 404 ] && pass "PATCH unknown source -> 404" || fail "PATCH unknown source -> 404 (got $C)"
curl -s -b "$JAR" "$BASE_URL/api/admin/sources" | python3 -c 'import json,sys;s=json.load(sys.stdin);assert isinstance(s,list) and all("auto_sign" in x and "next_auto_sync_at" in x for x in s)' 2>/dev/null \
  && pass "sources list has automation fields" || fail "sources list has automation fields"
C="$(code -X POST -b "$JAR" "${H[@]}" -H 'Content-Type: application/json' -d '{"kind":"github","url":"o/r","app_id":999999}' "$BASE_URL/api/admin/sources")"
[ "$C" = 404 ] && pass "link GitHub repo to unknown app -> 404" || fail "link GitHub repo to unknown app -> 404 (got $C)"
C="$(code -X POST -b "$JAR" "${H[@]}" -H 'Content-Type: application/json' -d '{"kind":"altstore","url":"https://example.com/s.json","app_id":1}' "$BASE_URL/api/admin/sources")"
[ "$C" = 400 ] && pass "app_id on an AltStore source -> 400" || fail "app_id on an AltStore source -> 400 (got $C)"

# --- app sign-ins ---
curl -s -b "$JAR" "$BASE_URL/api/app-sign-ins" | python3 -c 'import json,sys;assert isinstance(json.load(sys.stdin),list)' 2>/dev/null \
  && pass "app sign-ins" || fail "app sign-ins"
C="$(code -X DELETE -b "$JAR" "${H[@]}" "$BASE_URL/api/app-sign-ins/999999999")"
[ "$C" = 404 ] && pass "end unknown app sign-in -> 404" || fail "end unknown app sign-in -> 404 (got $C)"

# --- signing health (expiry dates, profile changed) ---
curl -s -b "$JAR" "$BASE_URL/api/admin/signing/status" | python3 -c 'import json,sys;s=json.load(sys.stdin);assert isinstance(s["warn_days"],int) and isinstance(s["profile_changed"],bool) and "push_certificate" in s and all(k in s[x] for x in ("certificate","profile") for k in ("expires_at","source","days_left","warning","expired"))' 2>/dev/null \
  && pass "signing status" || fail "signing status"
C="$(code -X PUT -b "$JAR" "${H[@]}" -H 'Content-Type: application/json' -d '{"profile_expires_at":"not a date"}' "$BASE_URL/api/admin/signing/expiry")"
[ "$C" = 400 ] && pass "invalid expiry date -> 400" || fail "invalid expiry date -> 400 (got $C)"
PREV_PROF="$(curl -s -b "$JAR" "$BASE_URL/api/admin/signing/status" | python3 -c 'import json,sys;print(json.dumps(json.load(sys.stdin)["profile"]["manual_expires_at"]))' 2>/dev/null || echo null)"
curl -s -X PUT -b "$JAR" "${H[@]}" -H 'Content-Type: application/json' -d '{"profile_expires_at":"2000-01-02"}' \
  "$BASE_URL/api/admin/signing/expiry" | python3 -c 'import json,sys;p=json.load(sys.stdin)["profile"];assert p["manual_expires_at"]=="2000-01-02T00:00:00Z" and p["expired"] and p["warning"]' 2>/dev/null \
  && pass "manual expiry date -> expired warning" || fail "manual expiry date -> expired warning"
curl -s -o /dev/null -X PUT -b "$JAR" "${H[@]}" -H 'Content-Type: application/json' -d "{\"profile_expires_at\":$PREV_PROF}" \
  "$BASE_URL/api/admin/signing/expiry" || true

# --- import an existing device and assign it by email ---
IMP_UDID="00008030-00AB5A0E0000102E"
printf 'Device ID\tDevice Name\tDevice Platform\n%s\tSmoke Imported\tios\n' "$IMP_UDID" > "$TMP/import.txt"
C="$(curl -s -o "$TMP/import.json" -w '%{http_code}' -b "$JAR" "${H[@]}" -F "file=@$TMP/import.txt;type=text/plain" \
  "$BASE_URL/api/admin/devices/import" || echo 000)"
python3 -c 'import json,sys;d=json.load(open(sys.argv[1]));assert d["imported"]+len(d["skipped"])==1 and "quota" in d' "$TMP/import.json" 2>/dev/null \
  && [ "$C" = 200 ] && pass "device import -> 200" || fail "device import -> 200 (got $C)"
IMP_ID="$(curl -s -b "$JAR" "$BASE_URL/api/admin/devices" | python3 -c 'import json,sys;print(next(d["id"] for d in json.load(sys.stdin)["devices"] if d["udid"].upper()==sys.argv[1]))' "$IMP_UDID" 2>/dev/null || true)"
if [ -n "$IMP_ID" ]; then
  curl -s -b "$JAR" "${H[@]}" -H 'Content-Type: application/json' -d '{"email":"smoke-claim@example.com"}' \
    "$BASE_URL/api/admin/devices/$IMP_ID/assign" -o "$TMP/assign.json" || true
  python3 -c 'import json,sys;d=json.load(open(sys.argv[1]));assert d["claim_email"]=="smoke-claim@example.com" or d["user_email"]=="smoke-claim@example.com"' "$TMP/assign.json" 2>/dev/null \
    && pass "assign by email" || fail "assign by email"
else
  fail "imported device listed"; fail "assign by email (no device)"
fi
printf 'udid,email\n%s,smoke-bulk@example.com\n' "$IMP_UDID" > "$TMP/assign.csv"
C="$(curl -s -o "$TMP/bulk.json" -w '%{http_code}' -b "$JAR" "${H[@]}" -F "file=@$TMP/assign.csv;type=text/csv" \
  "$BASE_URL/api/admin/devices/assign-bulk" || echo 000)"
python3 -c 'import json,sys;d=json.load(open(sys.argv[1]));assert d["assigned"]+d["claimed"]+len(d["skipped"])==1' "$TMP/bulk.json" 2>/dev/null \
  && [ "$C" = 200 ] && pass "bulk assign -> 200" || fail "bulk assign -> 200 (got $C)"
if [ -n "$IMP_ID" ]; then
  curl -s -X PATCH -b "$JAR" "${H[@]}" -H 'Content-Type: application/json' -d '{"name":"Smoke Renamed"}' \
    "$BASE_URL/api/admin/devices/$IMP_ID" -o "$TMP/rename.json" || true
  python3 -c 'import json,sys;d=json.load(open(sys.argv[1]));assert d["name"]=="Smoke Renamed" and "ios_version" in d' "$TMP/rename.json" 2>/dev/null \
    && pass "rename device" || fail "rename device"
fi

# --- optional IPA flow (the smoke user's device was approved above, so it gets install links) ---
if [ -n "${SMOKE_IPA:-}" ]; then
  if [ -f "$SMOKE_IPA" ]; then
    curl -s -b "$JAR" "${H[@]}" -F "file=@$SMOKE_IPA" -o "$TMP/ver.json" "$BASE_URL/api/admin/apps/upload" || true
    VID="$(python3 -c 'import json,sys;d=json.load(open(sys.argv[1]));print(d["id"],d["app_id"])' "$TMP/ver.json" 2>/dev/null || true)"
    if [ -z "$VID" ]; then fail "ipa upload"; else
      pass "ipa upload"
      APP_ID="${VID#* }"; VID="${VID%% *}"
      [ "$(code -X POST -b "$JAR" "${H[@]}" "$BASE_URL/api/admin/versions/$VID/sign")" = 202 ] && pass "sign -> 202" || fail "sign -> 202"
      ST=""
      for _ in $(seq 1 60); do
        ST="$(curl -s -b "$JAR" "$BASE_URL/api/admin/versions" | python3 -c 'import json,sys;v=[x for x in json.load(sys.stdin) if x["id"]==int(sys.argv[1])];print(v[0]["status"] if v else "")' "$VID" 2>/dev/null || true)"
        [ "$ST" = signed ] || [ "$ST" = failed ] && break
        sleep 1
      done
      [ "$ST" = signed ] && pass "version signed" || fail "version signed (status=$ST)"
      [ "$(code -X POST -b "$JAR" "${H[@]}" "$BASE_URL/api/admin/versions/$VID/publish")" = 200 ] && pass "publish -> 200" || fail "publish -> 200"
      C="$(code -b "$JAR" "$BASE_URL/api/apps/$APP_ID/icon")"
      if [ "$C" = 200 ]; then pass "icon from the IPA -> 200"
      else echo "INFO: no icon from this IPA (got $C; the IPA made by make-test-source.py has one)"; fi
      # a user without an approved device gets no install link
      JAR2="$TMP/jar2"
      curl -s -c "$JAR2" -b "$JAR2" -o /dev/null "$BASE_URL/auth/dev-login?email=smoke-nodevice@example.com" || true
      C="$(curl -s -o "$TMP/nolink.json" -w '%{http_code}' -X POST -b "$JAR2" "${H[@]}" "$BASE_URL/api/apps/$APP_ID/install-link" || echo 000)"
      grep -q 'no approved device' "$TMP/nolink.json" && [ "$C" = 409 ] \
        && pass "install-link without approved device -> 409" || fail "install-link without approved device -> 409 (got $C)"
      MURL="$(curl -s -X POST -b "$JAR" "${H[@]}" "$BASE_URL/api/apps/$APP_ID/install-link" | python3 -c 'import json,sys;print(json.load(sys.stdin)["manifest_url"])' 2>/dev/null || true)"
      if [ -n "$MURL" ]; then
        # manifest URL is built from BASE_URL; rewrite host to the one we are testing
        MURL="$BASE_URL/${MURL#*://*/}"
        curl -s "$MURL" -o "$TMP/manifest.plist" || true
        python3 -c 'import plistlib,sys;d=plistlib.load(open(sys.argv[1],"rb"));assert d["items"][0]["assets"]' "$TMP/manifest.plist" 2>/dev/null \
          && pass "manifest plist valid" || fail "manifest plist valid"
        [ "$(code -I "$MURL")" = 200 ] && pass "HEAD manifest -> 200" || fail "HEAD manifest -> 200"
        C="$(code -X PUT -b "$JAR" "${H[@]}" -H 'Content-Type: application/json' -d '{"rating":5,"text":"smoke"}' "$BASE_URL/api/apps/$APP_ID/review")"
        [ "$C" = 200 ] && pass "review -> 200" || fail "review -> 200 (got $C)"
        curl -s -b "$JAR" "$BASE_URL/api/apps/$APP_ID" | python3 -c 'import json,sys;assert json.load(sys.stdin)["rating"]["count"]>=1' 2>/dev/null \
          && pass "app rating counts the review" || fail "app rating counts the review"
        C="$(code -X POST -b "$JAR" "${H[@]}" -H 'Content-Type: application/json' -d '{"kind":"other","text":"smoke test report"}' "$BASE_URL/api/apps/$APP_ID/reports")"
        [ "$C" = 201 ] && pass "report -> 201" || fail "report -> 201 (got $C)"
        C="$(code -X PATCH -b "$JAR" "${H[@]}" -H 'Content-Type: application/json' -d '{"signing_bundle_id":"not a bundle id"}' "$BASE_URL/api/admin/apps/$APP_ID")"
        [ "$C" = 400 ] && pass "invalid signing_bundle_id -> 400" || fail "invalid signing_bundle_id -> 400 (got $C)"
        curl -s -X PATCH -b "$JAR" "${H[@]}" -H 'Content-Type: application/json' -d '{"signing_bundle_id":"org.ipa-store.smoke.override"}' \
          "$BASE_URL/api/admin/apps/$APP_ID" | python3 -c 'import json,sys;a=json.load(sys.stdin);assert a["signing_bundle_id"]=="org.ipa-store.smoke.override" and a["resign_needed"] is True' 2>/dev/null \
          && pass "signing_bundle_id set, resign_needed" || fail "signing_bundle_id set, resign_needed"
        curl -s -X PATCH -b "$JAR" "${H[@]}" -H 'Content-Type: application/json' -d '{"signing_bundle_id":null}' \
          "$BASE_URL/api/admin/apps/$APP_ID" | python3 -c 'import json,sys;a=json.load(sys.stdin);assert a["signing_bundle_id"] is None and a["resign_needed"] is False' 2>/dev/null \
          && pass "signing_bundle_id cleared" || fail "signing_bundle_id cleared"
      else fail "install-link"; fi
    fi
  else
    fail "SMOKE_IPA not found: $SMOKE_IPA"
  fi
fi

# --- logout: dev login has no IdP session, so there is nowhere else to go ---
C="$(curl -s -o "$TMP/logout.json" -w '%{http_code}' -X POST -b "$JAR" -c "$JAR" "${H[@]}" "$BASE_URL/auth/logout" || echo 000)"
python3 -c 'import json,sys;assert json.load(open(sys.argv[1])) == {"redirect": None}' "$TMP/logout.json" 2>/dev/null \
  && [ "$C" = 200 ] && pass "logout -> 200 {redirect: null}" || fail "logout -> 200 {redirect: null} (got $C)"
[ "$(code -b "$JAR" "$BASE_URL/api/me")" = 401 ] && pass "after logout /api/me -> 401" || fail "after logout /api/me -> 401"

echo
if [ "$FAILS" -eq 0 ]; then echo "ALL CHECKS PASSED"; else echo "$FAILS CHECK(S) FAILED"; exit 1; fi

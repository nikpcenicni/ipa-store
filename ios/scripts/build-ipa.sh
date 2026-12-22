#!/usr/bin/env bash
# Builds the unsigned IPA that the store signs like any other app (Ad Hoc, with the operator's own certificate).
#   ios/scripts/build-ipa.sh [output directory, default ios/build]   → IPA-Store-<version>.ipa
# No Apple account needed. DEFAULT_STORE=https://store.example.com fills in the address on the sign-in screen.
set -euo pipefail

IOS="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ROOT="$(cd "$IOS/.." && pwd)"
OUT="${1:-$IOS/build}"
VERSION="$(tr -d '[:space:]' < "$ROOT/VERSION")"
# An iOS version is digits only: 1.2.0-rc.1 is version 1.2.0. The build number tells them apart and always grows.
BUILD="${BUILD_NUMBER:-$(git -C "$ROOT" rev-list --count HEAD)}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

xcodebuild build -quiet -project "$IOS/IPAStore.xcodeproj" -scheme IPAStore -configuration Release \
  -destination 'generic/platform=iOS' -derivedDataPath "$WORK/dd" \
  MARKETING_VERSION="${VERSION%%-*}" CURRENT_PROJECT_VERSION="$BUILD" IPA_STORE_DEFAULT_ADDRESS="${DEFAULT_STORE:-}" \
  CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO

mkdir -p "$WORK/Payload" "$OUT"
cp -R "$WORK/dd/Build/Products/Release-iphoneos/IPAStore.app" "$WORK/Payload/"
IPA="$(cd "$OUT" && pwd)/IPA-Store-$VERSION.ipa"
rm -f "$IPA"
(cd "$WORK" && zip -qry "$IPA" Payload)
echo "$IPA"

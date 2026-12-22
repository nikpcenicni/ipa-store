#!/usr/bin/env bash
# Runs the app's UI tests against a real backend with sample data (dev login, fake zsign; nothing from Apple).
#   ios/scripts/ui-tests.sh ["iPhone 17 Pro" "iPad Pro 13-inch (M5)" ...]     simulators, default: one of each
#   KEEP_STORE=1 ios/scripts/ui-tests.sh                                      only start and fill the store, to run the app from Xcode
# PYTHON picks the interpreter with backend/requirements.txt installed (default python3). PORT defaults to 8000.
# RESULTS is where the .xcresult bundles go, with a screenshot of every screen (default: a temporary directory).
set -euo pipefail

IOS="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ROOT="$(cd "$IOS/.." && pwd)"
PY="${PYTHON:-python3}"
PORT="${PORT:-8000}"
RESULTS="${RESULTS:-$(mktemp -d)}"
BASE_URL="http://localhost:$PORT"
DATA="" STORE_PID=""

stop_store() {
  if [ -n "$STORE_PID" ]; then kill "$STORE_PID" 2>/dev/null || true; wait "$STORE_PID" 2>/dev/null || true; fi
  if [ -n "$DATA" ]; then rm -rf "$DATA"; fi
  STORE_PID="" DATA=""
}
trap stop_store EXIT

start_store() {
  if curl -s -o /dev/null "$BASE_URL/healthz"; then echo "port $PORT is in use" >&2; exit 1; fi
  DATA="$(mktemp -d)"
  mkdir -p "$DATA/certs" "$DATA/storage"
  touch "$DATA/certs/dist.p12" "$DATA/certs/adhoc.mobileprovision"
  (cd "$ROOT/backend" && exec env SESSION_SECRET=ui-tests ALLOW_DEV_LOGIN=1 RATE_LIMIT_PER_MINUTE=0 BASE_URL="$BASE_URL" \
    DATABASE_URL="sqlite:///$DATA/store.db" STORAGE_DIR="$DATA/storage" SOURCE_SYNC_HOURS=0 \
    P12_PATH="$DATA/certs/dist.p12" PROV_PATH="$DATA/certs/adhoc.mobileprovision" ZSIGN_BIN="$ROOT/scripts/fake-zsign.sh" \
    "$PY" -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT" --no-access-log --log-level error) &
  STORE_PID=$!
  for _ in $(seq 50); do curl -s -o /dev/null "$BASE_URL/healthz" && break; sleep 0.2; done
  "$PY" "$IOS/scripts/seed-store.py" "$BASE_URL"
}

if [ "${KEEP_STORE:-0}" = 1 ]; then
  start_store
  echo "store running at $BASE_URL (Ctrl-C stops it); sign in with that address"
  wait "$STORE_PID"
  exit
fi

[ $# -gt 0 ] || set -- "iPhone 17 Pro" "iPad Pro 13-inch (M5)"
for device in "$@"; do
  start_store   # fresh data for every device: the tests change it
  result="$RESULTS/$(echo "$device" | tr -cs 'A-Za-z0-9' '-' | sed 's/-$//').xcresult"
  rm -rf "$result"
  TEST_RUNNER_TEST_STORE_URL="$BASE_URL" xcodebuild test -quiet -project "$IOS/IPAStore.xcodeproj" -scheme IPAStore \
    -destination "platform=iOS Simulator,name=$device" -only-testing:IPAStoreUITests -parallel-testing-enabled NO \
    ${DERIVED_DATA:+-derivedDataPath "$DERIVED_DATA"} -resultBundlePath "$result"
  echo "passed on $device: $result"
  stop_store
done

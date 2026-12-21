#!/usr/bin/env bash
# Starts the real backend for the Playwright tests: dev login, fake zsign, a fresh SQLite database and
# storage under e2e/.data, and empty placeholder certificate files (the backend only checks they exist).
# E2E_PYTHON picks the interpreter (default python3). The port is 8000 because the frontend's dev and
# preview proxy (frontend/vite.config.ts) points there.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
PY="${E2E_PYTHON:-python3}"
DATA="$HERE/.data"

rm -rf "$DATA"
mkdir -p "$DATA/certs" "$DATA/storage"
touch "$DATA/certs/dist.p12" "$DATA/certs/adhoc.mobileprovision"

export SESSION_SECRET=e2e ALLOW_DEV_LOGIN=1 RATE_LIMIT_PER_MINUTE=0 SOURCE_ALLOW_HTTP=1 SOURCE_ALLOWED_HOSTS=localhost \
       BASE_URL=http://127.0.0.1:4173 \
       DATABASE_URL="sqlite:///$DATA/store.db" STORAGE_DIR="$DATA/storage" \
       P12_PATH="$DATA/certs/dist.p12" PROV_PATH="$DATA/certs/adhoc.mobileprovision" \
       ZSIGN_BIN="$ROOT/scripts/fake-zsign.sh"

cd "$ROOT/backend"
exec "$PY" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log

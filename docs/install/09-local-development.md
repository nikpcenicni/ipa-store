# Local development

No Apple account, certificates or identity provider are needed: a dev login and a fake `zsign` stand in for them.

## Requirements
Python 3.12+, Node 22+, and optionally Docker.

## Backend
```bash
cd backend
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
mkdir -p ../.dev/certs ../.dev/storage && touch ../.dev/certs/dist.p12 ../.dev/certs/adhoc.mobileprovision

export SESSION_SECRET=dev BASE_URL=http://localhost:5173 ALLOW_DEV_LOGIN=1 SOURCE_ALLOW_HTTP=1 \
       DATABASE_URL=sqlite:///../.dev/store.db STORAGE_DIR=../.dev/storage \
       P12_PATH=../.dev/certs/dist.p12 PROV_PATH=../.dev/certs/adhoc.mobileprovision \
       ZSIGN_BIN=$PWD/../scripts/fake-zsign.sh SOURCE_ALLOWED_HOSTS=localhost
uvicorn app.main:app --reload --port 8000
```
The placeholder cert files only need to **exist**: the application never reads them, and the fake zsign just copies the IPA.

Tests:
```bash
python -m pytest -q
```

## Frontend
```bash
cd frontend
npm ci
npm run dev          # http://localhost:5173, proxies backend paths to :8000
```
Log in without an IdP:
- admin: <http://localhost:5173/auth/dev-login?email=admin@example.com&admin=1>
- user: <http://localhost:5173/auth/dev-login?email=user@example.com>

`npm run build` type-checks and builds; `npx vitest run` runs the unit tests.

Install buttons only appear for a user with an approved device (otherwise the pages offer *Register this device*):
register a fake device (see *Test data*) and approve it in **Admin → Devices**.

## Test data
```bash
python3 scripts/make-test-source.py --out-dir .dev/src --base-url http://localhost:8001 --version 1.0 --ipa
python3 -m http.server 8001 -d .dev/src
```
Add the source `http://localhost:8001/source.json` in **Admin → Sources** and click **Sync now**. Re-run the script with `--version 1.1` and sync again to see version detection. Upload `.dev/src/Test-1.0.ipa` to test the upload path.

Register a fake device without a phone:
```bash
curl -s -c jar "http://localhost:8000/auth/dev-login?email=me@example.com&admin=1" -o /dev/null
URL=$(curl -s -b jar http://localhost:8000/register/profile | python3 -c "import sys,plistlib;print(plistlib.loads(sys.stdin.buffer.read())['PayloadContent']['URL'])")
printf '<?xml version="1.0"?><plist version="1.0"><dict><key>UDID</key><string>00008110-000A1B2C3D4E5F60</string><key>PRODUCT</key><string>iPhone15,2</string><key>VERSION</key><string>22A</string></dict></plist>' \
  | curl -s -o /dev/null -w '%{http_code}\n' --data-binary @- "${URL/localhost:5173/localhost:8000}"    # 301
```

## End-to-end tests
Playwright tests in `e2e/` drive Chromium against the real backend and the built frontend. They need nothing from Apple: the backend runs with dev login, the fake zsign, empty placeholder cert files and a fresh SQLite database in `e2e/.data/` (wiped on every run).
```bash
(cd frontend && npm ci)
cd e2e
npm ci
npx playwright install chromium            # once; CI uses --with-deps
E2E_PYTHON=$PWD/../backend/.venv/bin/python npx playwright test    # E2E_PYTHON defaults to python3
```
Playwright starts both servers itself (`e2e/start-backend.sh` and `vite build && vite preview`). Ports **8000** (backend, where `frontend/vite.config.ts` proxies to) and **4173** (frontend) must be free. Run one file with `npx playwright test tests/install.spec.ts`, or watch it with `--headed`. On failure, `npx playwright show-trace test-results/<test>/trace.zip` replays the run; in CI the `e2e` job uploads the report and traces as the `playwright-report` artifact.

The tests seed users and devices through the API (dev login, then the same fake UDID callback as `scripts/smoke.sh`) and find elements by role and visible text, so renaming a button or heading means updating the test.

## iPhone and iPad app
Needs macOS with Xcode 26. See [`ios/README.md`](../../ios/README.md).
```bash
KEEP_STORE=1 PYTHON=$PWD/backend/.venv/bin/python ios/scripts/ui-tests.sh    # a store with sample data on :8000
open ios/IPAStore.xcodeproj                                                  # run it in a simulator, sign in to http://localhost:8000
```

## Full stack with Docker Compose
```bash
cd docker
cp .env.example .env
mkdir -p certs && touch certs/dist.p12 certs/adhoc.mobileprovision    # CERTS_DIR defaults to ./certs
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d --build
BASE_URL=http://localhost:8080 ../scripts/smoke.sh
```
The dev override serves plain HTTP on :8080 and enables dev login. To exercise signing with the fake zsign (`SMOKE_IPA=...`), add a `docker-compose.local.yml`:
```yaml
services:
  backend:
    environment: {ZSIGN_BIN: /opt/fake-zsign.sh}
    volumes: ["../scripts/fake-zsign.sh:/opt/fake-zsign.sh:ro"]
```
and include it with a third `-f`.

## Helm chart
```bash
helm lint deploy/helm/ipa-store --set baseUrl=https://ipa.example.com --set certs.existingSecret=c
helm template t deploy/helm/ipa-store --set baseUrl=https://ipa.example.com --set certs.existingSecret=c --set ingress.enabled=true
```

## Before opening a pull request
```bash
(cd backend && python -m pytest -q)
python3 -m pytest -q tests/
(cd frontend && npm run build)
(cd e2e && npx playwright test)
PYTHON=$PWD/backend/.venv/bin/python ios/scripts/ui-tests.sh     # if ios/ or the API changed; CI runs only the app's unit tests
helm lint deploy/helm/ipa-store --set baseUrl=https://x.example --set certs.existingSecret=c
```
CI runs the same checks (`.github/workflows/ci.yml`).

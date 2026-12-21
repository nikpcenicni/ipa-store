# ipa-store backend

FastAPI + SQLAlchemy (SQLite) + Authlib OIDC. API contract: `../docs/api-contract.md`.

## Run

    pip install -r requirements.txt
    SESSION_SECRET=change-me DATABASE_URL=sqlite:///./store.db STORAGE_DIR=./storage \
      ALLOW_DEV_LOGIN=1 uvicorn app.main:app --port 8000      # ALLOW_DEV_LOGIN: local testing only

Tables are created on startup. `GET /healthz` → `{"ok":true}`.

## Test

    pip install -r requirements-dev.txt
    python -m pytest -q

Tests use a temp DB/storage, a fake `ZSIGN_BIN` script and empty placeholder cert files
(only `os.path.exists` is ever used on `P12_PATH` / `PROV_PATH`; contents are never read).

## Environment

See the table in `../docs/api-contract.md`. `SESSION_SECRET` is required.

## Notes

- Jobs run in-process threads behind one lock (one sign job at a time). Jobs left running by a crash
  are marked failed on startup.
- `SOURCE_ALLOWED_HOSTS` gates source JSON *and* IPA downloads, including every redirect hop.
- Install tokens: `<app_id>.<version_id>.<exp>.<hmac>`; valid `INSTALL_TOKEN_TTL` seconds.
- Metrics counters for source syncs / installs are in-process (reset on restart); the rest come from the DB.
- App Store Connect automation (`ASC_ENABLED=1`) lives in `app/services/asc.py`: the only module that reads the
  `.p8` API key and writes signing material (the profile and `.p12` it obtains from Apple, into `ASC_SIGNING_DIR`).
  Tests run it against an in-memory fake of the API (`tests/test_asc.py`).

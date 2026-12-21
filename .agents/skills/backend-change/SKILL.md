---
name: backend-change
description: Implement or modify backend behaviour (FastAPI, SQLAlchemy/SQLite, Authlib OIDC, zsign signing, source sync) while preserving the security invariants. Use for any edit under backend/.
metadata:
  model-tier: balanced
---

# Backend change

## Map
- `app/main.py`: app factory, start-up (create tables, recover stuck jobs, seed sources)
- `app/config.py`: every env var (add new ones here **and** in `docs/api-contract.md`, `docker/.env.example`, the Helm `configmap.yaml` and `values.yaml`)
- `app/deps.py`: `require_user`, `require_admin`, CSRF header check
- `app/routes/*`: thin HTTP layer. `app/services/*`: logic (signer, jobs, source_sync, mobileconfig, udid_parse, manifest, install_tokens, notify, ipa_info)
- `tests/`: pytest with a temp DB and storage, `ALLOW_DEV_LOGIN=1`, a fake zsign and **empty** placeholder cert files

## Invariants to keep
- Every `/api/*` route depends on `require_user`; every `/api/admin/*` route on `require_admin`. State-changing routes require `X-Requested-With: ipa-store`.
- Path IDs are typed `int`. Users only ever see their own devices.
- Redirect targets (`next`) must be relative paths.
- Cert files: only `os.path.exists` / `os.stat`. `P12_PASSWORD` is redacted (`***`) in job logs.
- Network fetches go through the allowlist helper in `source_sync` (checked on every redirect hop), are streamed to disk and size-capped.
- `subprocess.run([...], shell=False, timeout=...)`.
- Only one sign job runs at a time (job runner lock). Device approval enqueues `resign_all`.
- Replace signed files atomically: write a temp file, then `os.replace`.
- No migrations framework: schema changes must be additive (new nullable columns or new tables), because `create_all` runs on start-up.

## Steps
1. Update `docs/api-contract.md` if the HTTP surface changes.
2. Implement it in a service, then wire it up in a route.
3. Add tests next to similar ones in `tests/` (happy path, auth 401/403, CSRF 403, invalid input).
4. `cd backend && python -m pytest -q` must pass.
5. If routes changed: update `scripts/smoke.sh` and, for new top-level paths, `docker/Caddyfile`, the Helm `ipa-store.backendPaths` helper and the frontend Vite proxy.

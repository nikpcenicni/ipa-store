# Deployment quickstart

Requirements: Docker + Compose v2, a domain pointing at the server (ports 80/443 open), an Apple Developer account.

1. **Configure**
   ```bash
   cd docker
   cp .env.example .env
   $EDITOR .env      # BASE_URL, SITE_ADDRESS, SESSION_SECRET (openssl rand -hex 32), OIDC_*, P12_PASSWORD, CERTS_DIR, SOURCE_ALLOWED_HOSTS
   ```
2. **Certs** (outside the repo): place `dist.p12` and `adhoc.mobileprovision` in `$CERTS_DIR` — see [manual-steps.md](manual-steps.md). Never commit them.
3. **Identity provider**: use your own OIDC provider, or `--profile authentik` (see manual-steps §1). Optional `--profile gotify` for push notifications.
4. **Start**
   ```bash
   docker compose up -d --build                     # app + caddy
   docker compose --profile authentik --profile gotify up -d   # with optionals
   docker compose ps
   curl -s https://your.domain/healthz
   ```
5. **First admin login**: browse to `https://your.domain/`, log in via OIDC with a user in group `ipa-store-admins`.
6. **Register a device**: on an iPhone in Safari open `/register`, install the profile; approve the device in Admin → Devices; then follow the batch loop in [manual-steps.md](manual-steps.md) §3 and [apple-portal-steps.md](apple-portal-steps.md).
7. **Add apps**: Admin → Sources (hosts must be in `SOURCE_ALLOWED_HOSTS`) or upload an IPA; sign; publish. Read [ip-responsibility.md](ip-responsibility.md).

## Local smoke test (no real certs, no OIDC)
```bash
cd docker
cp .env.example .env     # edit P12_PATH/PROV_PATH/ZSIGN_BIN as needed; the dev override sets ALLOW_DEV_LOGIN=1
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d --build
BASE_URL=http://localhost:8080 ../scripts/smoke.sh
```
`scripts/fake-zsign.sh` can stand in for zsign (`ZSIGN_BIN`) and `scripts/make-test-source.py` generates a test AltStore source. See [../tests/checklist.md](../tests/checklist.md) and [https.md](https.md).

Notes: `/metrics` is only reachable from private networks via Caddy (or set `METRICS_TOKEN`). Back up the `data` and `storage` volumes.

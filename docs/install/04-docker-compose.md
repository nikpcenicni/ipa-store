# 4a. Install with Docker Compose

Result: Caddy (HTTPS via Let's Encrypt) → backend + frontend on one host, data in Docker volumes, signing files bind-mounted read-only.

```
:443 caddy ─┬─ backend:8000   volumes: data → /data, storage → /storage, $CERTS_DIR → /certs (ro)
            └─ frontend:80
optional profiles: authentik (server, worker, postgres), gotify
```

## 1. Install Docker
Ubuntu or Debian:
```bash
sudo apt-get update && sudo apt-get install -y ca-certificates curl git
sudo install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/$(. /etc/os-release; echo "$ID")/gpg | sudo tee /etc/apt/keyrings/docker.asc >/dev/null
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/$(. /etc/os-release; echo "$ID") $(. /etc/os-release; echo "$VERSION_CODENAME") stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list
sudo apt-get update && sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker "$USER"   # log out and back in
docker compose version            # must be v2.24 or newer
```

Firewall (if you use ufw):
```bash
sudo ufw allow 22/tcp && sudo ufw allow 80/tcp && sudo ufw allow 443/tcp && sudo ufw enable
```

## 2. Get the code
```bash
sudo mkdir -p /opt/ipa-store && sudo chown "$USER" /opt/ipa-store
git clone https://github.com/nikpcenicni/ipa-store.git /opt/ipa-store
cd /opt/ipa-store
git checkout v0.5.0          # the release you want: see CHANGELOG.md or the GitHub releases page
cd docker
```
The checkout provides the compose file, Caddyfile and docs that match that release. Releases are tagged `vX.Y.Z` ([versioning](../../CONTRIBUTING.md#versioning)); `main` is the development branch.

## 3. Signing files
Follow [02-apple-signing.md §2.6](02-apple-signing.md#26-put-the-files-on-the-server). Afterwards:
```bash
sudo ls -ln /srv/ipa-store/certs
# -r-------- 1 10001 10001 ... adhoc.mobileprovision
# -r-------- 1 10001 10001 ... dist.p12
```
The backend container runs as uid 10001 and must be able to read both files.

## 4. Configure `.env`
```bash
cp .env.example .env
chmod 600 .env
```
Edit `.env`. These are the values that matter on day one:

| Variable | Example | Notes |
|---|---|---|
| `SITE_ADDRESS` | `ipa.example.com` | Caddy site; a bare domain gets an automatic Let's Encrypt certificate |
| `ACME_EMAIL` | `you@example.com` | expiry notices from Let's Encrypt |
| `BASE_URL` | `https://ipa.example.com` | **must** match `SITE_ADDRESS` and be https |
| `SESSION_SECRET` | `openssl rand -hex 32` | changing it logs everyone out |
| `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET`, `OIDC_SCOPES`, `OIDC_ROLE_CLAIM`, `OIDC_ADMIN_VALUE`, `OIDC_REQUIRE_EMAIL_VERIFIED`, `OIDC_RP_LOGOUT` | | from step 3 ([Authentik](03-oidc-authentik.md#36-values-for-the-store) / [Keycloak](03-oidc-keycloak.md#34-values-for-the-store)) |
| `CERTS_DIR` | `/srv/ipa-store/certs` | host directory, mounted at `/certs` |
| `P12_PATH` / `PROV_PATH` | `/certs/dist.p12` / `/certs/adhoc.mobileprovision` | paths **inside** the container |
| `P12_PASSWORD` | | the export password from step 2 |
| `ZSIGN_BIN` | `/usr/local/bin/zsign` | already built into the backend image |
| `SIGNING_TEAM_ID` | `VSPG89DF28` | your Apple team ID (developer.apple.com → Membership details). Without it, apps signed with a wildcard profile install but do not launch |
| `SOURCE_ALLOWED_HOSTS` | `github.com,objects.githubusercontent.com` | every host source JSON or IPAs are fetched from, including redirect targets. Only `https://` URLs are fetched. List the sources' icon hosts too: otherwise those apps show a letter instead of their icon |
| `ALLOW_DEV_LOGIN` | `0` | **never `1` in production** |

Optional:

| Variable | Purpose |
|---|---|
| `DEVICE_LIMIT` / `DEVICE_WARN` | quota (100 / 80) |
| `INSTALL_TOKEN_TTL` / `REG_TOKEN_TTL` | lifetime of install links (3600 s) / enrollment tokens (900 s) |
| `ENROLL_REQUIRE_SIGNATURE` | `1` refuses devices whose enrollment is not signed by Apple's device certificate (`0`: accepts and marks them). See [Troubleshooting](08-troubleshooting.md#a-device-shows-not-verified) before turning it on |
| `SESSION_MAX_AGE` | how long a login lasts, however active (43200 s = 12 h) |
| `APP_TOKEN_MAX_AGE` | how long a sign-in of the [iPhone and iPad app](10-ios-app.md) lasts (2592000 s = 30 days) |
| `SOURCE_SYNC_HOURS` | how often sources sync by themselves (6; `0` off). See [Operations › Automatic source sync](07-operations.md#automatic-source-sync) |
| `EXPIRY_WARN_DAYS` | how long before the certificate, profile or MDM push certificate expires admins are warned (30). See [Operations › Expiry warnings](07-operations.md#expiry-warnings) |
| `IOS_BUILDS_URL`, `IOS_BUILDS_SYNC_HOURS` | keep the iOS version table current between upgrades (off). See [Operations › Device names and iOS versions](07-operations.md#device-names-and-ios-versions) |
| `GITHUB_TOKEN` | raises GitHub's API limit for GitHub release sources |
| `MDM_ENABLED`, `MDM_PUSH_CERT_PATH`, `MDM_PUSH_KEY_PATH`, `MDM_SYNC_HOURS` | [app sync](11-app-sync.md): a profile that lets the store read which versions of its apps a device has (off) |
| `METRICS_TOKEN` | require `Authorization: Bearer` on `/metrics` |
| `RATE_LIMIT_PER_MINUTE` | requests per client IP per minute to `/auth/*` and `/register/*` (30; `0` off). See [Operations › Rate limiting](07-operations.md#rate-limiting) |
| `GOTIFY_URL`, `GOTIFY_TOKEN` | push notifications to admins |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_TLS`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `NOTIFY_EMAIL_TO` | email notifications to admins |
| `SOURCES_CONFIG` | path to a JSON list of sources to seed at start-up |
| `ASC_ENABLED`, `ASC_KEY_ID`, `ASC_ISSUER_ID`, `ASC_KEY_PATH`, `ASC_BUNDLE_ID`, `ASC_CERTIFICATE_ID`, `ASC_AUTO_SYNC` | App Store Connect API automation ([02 §2.7](02-apple-signing.md#27-optional-automate-with-the-app-store-connect-api)) |

## 5. Start
**Published images (recommended):** set `IPA_STORE_VERSION` in `.env` to the release you checked out (for example `0.5.0`), then:
```bash
docker compose pull backend frontend
docker compose up -d
```
**Or build from the checkout:** leave `IPA_STORE_VERSION` empty and run `docker compose up -d --build` (the first build compiles zsign: 3-5 minutes).

Then:
```bash
docker compose ps                             # backend should become "healthy"
docker compose logs -f caddy                  # watch for "certificate obtained successfully"
curl -fsS https://ipa.example.com/healthz     # {"ok":true,"version":"0.5.0"}
```
With the optional services, add `--profile authentik --profile gotify` to the `up` command.

## 6. Verify
```bash
curl -fsS https://ipa.example.com/healthz                 # {"ok":true,"version":"0.5.0"}
curl -s -o /dev/null -w '%{http_code}\n' https://ipa.example.com/api/me      # 401
curl -sI https://ipa.example.com/ | grep -i strict-transport                 # HSTS present
docker compose exec backend zsign -v                       # zsign is installed
docker compose exec backend ls -l /certs                   # both files visible, read-only
```
Then open `https://ipa.example.com/` in a browser and log in. Continue with [06-first-run.md](06-first-run.md).

## 7. Run on boot
`restart: unless-stopped` is set on all services, so the stack comes back after a reboot as long as Docker starts on boot (`sudo systemctl enable docker`).

## Updating
See [07-operations.md](07-operations.md#upgrades).

## Smoke test without real certificates or an IdP
See [09-local-development.md](09-local-development.md#full-stack-with-docker-compose).

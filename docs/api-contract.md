# API Contract

The backend, frontend, reverse-proxy configuration and smoke test are all built
against this document. Change it first, then the code, so that the pieces stay in step.

## Topology

```
iPhone / browser ──HTTPS──> Caddy (docker/Caddyfile, :443)
                              ├─ /api/*  /auth/*  /register/profile  /register/udid
                              │  /manifest/*  /ipas/*  /metrics  /healthz   ──> backend:8000 (FastAPI)
                              └─ everything else                            ──> frontend:80 (nginx, SPA, index.html fallback)
```

SPA routes (client side, react-router): `/`, `/apps`, `/install/:appId`, `/register`,
`/admin/devices`, `/admin/sources`. Note `/register` (SPA page) vs
`/register/profile` and `/register/udid` (backend) — Caddy matches the two
backend paths exactly.

## Environment variables (backend)

| Var | Default | Meaning |
|---|---|---|
| `BASE_URL` | `http://localhost:8080` | Public origin, used in mobileconfig + manifest URLs. Must be https in production. |
| `DATABASE_URL` | `sqlite:////data/store.db` | SQLAlchemy URL |
| `STORAGE_DIR` | `/storage` | raw/ and signed/ IPAs live here |
| `SESSION_SECRET` | (required) | Cookie signing + HMAC for install tokens |
| `OIDC_ISSUER` | | e.g. `https://auth.example.com/application/o/ipa-store/` (discovery = `{issuer}/.well-known/openid-configuration`) |
| `OIDC_CLIENT_ID` / `OIDC_CLIENT_SECRET` | | |
| `OIDC_SCOPES` | `openid email profile groups` | |
| `OIDC_ROLE_CLAIM` | `groups` | Claim holding a string or list of strings |
| `OIDC_ADMIN_VALUE` | `ipa-store-admins` | Value in role claim that grants admin |
| `ALLOW_DEV_LOGIN` | `0` | `1` enables `GET /auth/dev-login` (tests/smoke ONLY; logs a loud warning) |
| `P12_PATH` | `/certs/dist.p12` | path only — never read by Python |
| `P12_PASSWORD` | | passed to zsign |
| `PROV_PATH` | `/certs/adhoc.mobileprovision` | path only — never read by Python |
| `ZSIGN_BIN` | `zsign` | binary path (tests use a fake script) |
| `SOURCE_ALLOWED_HOSTS` | `` | comma list of hostnames sources AND IPA downloads may be fetched from; anything else is refused |
| `SOURCES_CONFIG` | `` | optional path to a JSON list `[{"name":..,"url":..}]` seeded on startup |
| `DEVICE_LIMIT` | `100` | hard block |
| `DEVICE_WARN` | `80` | warning threshold |
| `INSTALL_TOKEN_TTL` | `3600` | seconds, for manifest/IPA links |
| `REG_TOKEN_TTL` | `900` | seconds, for one-time registration token |
| `METRICS_TOKEN` | `` | if set, `/metrics` requires `Authorization: Bearer <token>` |
| `GOTIFY_URL` / `GOTIFY_TOKEN` | | notifications enabled when both set |
| `SMTP_HOST` `SMTP_PORT` `SMTP_USER` `SMTP_PASSWORD` `SMTP_FROM` `NOTIFY_EMAIL_TO` | | email enabled when `SMTP_HOST` and `NOTIFY_EMAIL_TO` set |

## Auth

Session = signed cookie (Starlette `SessionMiddleware`, `https_only` when BASE_URL is https, SameSite=Lax).

- `GET /auth/login?next=/path` → 302 to IdP. `next` must be a relative path starting with `/` (open-redirect guard).
- `GET /auth/callback` → upserts user (`sub`, `email`, `name`, `is_admin` recomputed every login), 302 to `next` (default `/apps`).
- `GET /auth/logout` → clears session, 302 `/`.
- `GET /auth/dev-login?email=a@b.c&admin=1&next=/apps` → only when `ALLOW_DEV_LOGIN=1`, else 404.
- `GET /api/me` → `200 {"id":1,"email":"..","name":"..","is_admin":true}` or `401 {"detail":"not authenticated"}`.

All `/api/*` routes require a session (401 otherwise). All `/api/admin/*` require admin (403 otherwise).
All state-changing `/api/*` requests (POST/PUT/DELETE) must also send header
`X-Requested-With: ipa-store` (CSRF guard; 403 if missing).

## Device registration

- `GET /register/profile` (session required; 302 to `/auth/login?next=/register` if not logged in)
  → creates a one-time `registration_tokens` row (random 32-byte urlsafe token, TTL `REG_TOKEN_TTL`)
  → `200`, `Content-Type: application/x-apple-aspen-config`,
    `Content-Disposition: attachment; filename="register-device.mobileconfig"`.
  Body: plist with `PayloadType: "Profile Service"`, `PayloadContent: {URL: "{BASE_URL}/register/udid?token=<tok>", DeviceAttributes: [UDID, PRODUCT, VERSION, SERIAL, DEVICE_NAME], Challenge: <tok>}`.
- `POST /register/udid?token=<tok>` (no session — called by iOS itself)
  → body is a PKCS#7-signed blob containing an XML plist; extract the `<?xml … </plist>` slice and parse with plistlib.
  → token must exist, be unused and unexpired (else 400). Marks token used.
  → upsert device by UDID: new → `pending`; existing → keep status, update name/model/os, reassign user only if the existing device is `pending`/`rejected`.
  → responds `301` `Location: {BASE_URL}/register?status=pending` (iOS requires a 301).

Device statuses: `pending`, `approved`, `rejected`, `disabled`. **`approved` + `disabled` count toward the quota** (Apple counts a device for the whole membership year).

## User API

- `GET /api/devices/mine` → `[Device]`
- `GET /api/apps` → `[App]` — only apps with a published version.
- `GET /api/apps/{id}` → `App` (404 if no published version)
- `POST /api/apps/{id}/install-link` → `{"itms_url": "itms-services://?action=download-manifest&url=<urlencoded manifest url>", "manifest_url": "...", "expires_at": "..."}`
  manifest url = `{BASE_URL}/manifest/{app_id}.plist?t=<token>`; token = HMAC(SESSION_SECRET, `app_id|version_id|exp`) + exp, urlsafe.

## Install (no session — iOS installd does not send cookies, so access is via signed token)

- `GET /manifest/{app_id}.plist?t=<token>` → `200 application/xml` manifest plist (items[0].assets software-package url = `{BASE_URL}/ipas/{version_id}.ipa?t=<token>`, metadata bundle-identifier, bundle-version, kind=software, title). Invalid/expired token → 403. Unknown app → 404.
- `GET /ipas/{version_id}.ipa?t=<token>` → signed IPA file (`application/octet-stream`), 403/404 as above.

## Admin API

```
GET  /api/admin/devices                 → {"devices":[Device+user_email], "quota": Quota}
POST /api/admin/devices/{id}/approve    → 202 {"device":Device,"job_id":int|null,"quota":Quota}
                                          409 {"detail":"device limit reached"} if counted >= DEVICE_LIMIT
                                          job_id null only if there are no published apps
POST /api/admin/devices/{id}/reject     → 200 Device
POST /api/admin/devices/{id}/disable    → 200 Device
GET  /api/admin/devices/export.txt      → Apple batch import file (see below)
POST /api/admin/resign-all              → 202 {"job_id": int}
GET  /api/admin/jobs?limit=20           → [Job]
GET  /api/admin/jobs/{id}               → Job

GET    /api/admin/sources               → [Source]
POST   /api/admin/sources  {name,url}   → 201 Source   (400 if host not in SOURCE_ALLOWED_HOSTS)
DELETE /api/admin/sources/{id}          → 204
POST   /api/admin/sources/{id}/sync     → 200 {"new_versions": int, "not_modified": bool}
GET    /api/admin/versions?status=new   → [Version+app_name]   (status optional)
POST   /api/admin/versions/{id}/sign    → 202 {"job_id": int}  (download if needed, sign; on success version becomes `signed`)
POST   /api/admin/versions/{id}/publish → 200 Version  (must be `signed`; previous published version of same app → `superseded`)
POST   /api/admin/apps/upload (multipart file=.ipa) → 201 Version (reads Info.plist from zip; status `new`)
```

Approve flow: approve device → write audit_log → create `resign_all` sign_job → run in background thread → return 202.
Operator still must import the export into Apple Portal and replace `PROV_PATH` BEFORE that job is useful; the UI must say so
and offer a "Re-sign all apps" button for after the profile is replaced.

### Apple export format (`export.txt`)

Tab-separated, UTF-8, `\n` line endings, header row exactly:

```
Device ID\tDevice Name\tDevice Platform
```

then one row per **approved** device: `<UDID>\t<name, tabs/newlines stripped, max 50 chars>\tios`.
`Content-Disposition: attachment; filename="apple-devices.txt"`.

## Shapes

```
Quota   {"counted": int, "limit": int, "warn_at": int, "warning": bool, "blocked": bool}
Device  {"id","udid","name","model","os_version","serial","status","user_id","created_at","approved_at"}
App     {"id","bundle_id","name","developer","icon_url","description","published_version": Version|null}
Version {"id","app_id","version","build_version","status","size","sha256","source_id","download_url","created_at","signed_at","error"}
        status ∈ new | downloading | signing | signed | published | superseded | failed
Source  {"id","name","url","last_synced_at","last_status","etag"}
Job     {"id","kind","status","target_version_id","created_at","started_at","finished_at","log","error"}
        kind ∈ sign | resign_all ; status ∈ queued | running | succeeded | failed
```

Timestamps are ISO-8601 UTC strings.

## Signing

`{ZSIGN_BIN} -f -k $P12_PATH -p $P12_PASSWORD -m $PROV_PATH -o <storage>/signed/<version_id>.ipa <storage>/raw/<sha256>.ipa`
via `subprocess.run([...], shell=False, timeout=600)`. Password is never logged (redact in job log).
Python checks only `os.path.exists` on cert paths. Re-sign of a published version replaces the signed file
atomically (write to temp, `os.replace`).

## Metrics (`GET /metrics`, Prometheus text)

`ipa_store_devices{status="..."}`, `ipa_store_device_quota_used`, `ipa_store_apps_published`,
`ipa_store_sign_jobs_total{kind,status}`, `ipa_store_source_sync_total{result}`, `ipa_store_installs_total` (manifest hits).

## Notifications

Events: device registered (pending), device approved, sign job failed, resign-all finished, new versions detected.
Fire-and-forget; failures logged, never raise.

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
`/admin/users`, `/admin/devices`, `/admin/reports`, `/admin/sources`, `/admin/sources/:sourceKey`,
`/admin/sources/:sourceKey/apps/:appId`, `/admin/sources/:sourceKey/apps/:appId/history`, `/admin/jobs`, `/admin/audit`
(`:sourceKey` is a source id, `all`, or `uploads` for versions without a source). Note `/register` (SPA page) vs
`/register/profile` and `/register/udid` (backend) — Caddy matches the two
backend paths exactly.

## Environment variables (backend)

| Var | Default | Meaning |
|---|---|---|
| `BASE_URL` | `http://localhost:8080` | Public origin, used in mobileconfig + manifest URLs. Must be https in production. |
| `DATABASE_URL` | `sqlite:////data/store.db` | SQLAlchemy URL |
| `STORAGE_DIR` | `/storage` | raw/ and signed/ IPAs live here |
| `SESSION_SECRET` | (required) | Cookie signing; install tokens use a key derived from it |
| `OIDC_ISSUER` | | e.g. `https://auth.example.com/application/o/ipa-store/` (discovery = `{issuer}/.well-known/openid-configuration`) |
| `OIDC_CLIENT_ID` / `OIDC_CLIENT_SECRET` | | |
| `OIDC_SCOPES` | `openid email profile groups` | |
| `OIDC_ROLE_CLAIM` | `groups` | Claim holding a string or list of strings |
| `OIDC_ADMIN_VALUE` | `ipa-store-admins` | Value in role claim that grants admin |
| `OIDC_REQUIRE_EMAIL_VERIFIED` | `1` | the `email` claim is stored only when `email_verified` is true (else the user's email is empty). Emails link devices to accounts, so an unverified one must not count. `0` trusts every email |
| `OIDC_RP_LOGOUT` | `1` | `1` = RP-initiated logout: `POST /auth/logout` also ends the IdP session by sending the browser to the IdP's `end_session_endpoint` (from discovery). Register `{BASE_URL}/` as a post-logout redirect URI at the IdP. `0` = only the store's session ends (the next login is silent while the IdP session lasts) |
| `ALLOW_DEV_LOGIN` | `0` | `1` enables `GET /auth/dev-login` (tests/smoke ONLY; logs a loud warning) |
| `P12_PATH` | `/certs/dist.p12` | path only — never read by Python |
| `P12_PASSWORD` | | passed to zsign in its environment as `ZSIGN_P12_PASSWORD`, never on the command line (see *Signing*) |
| `PROV_PATH` | `/certs/adhoc.mobileprovision` | path only — never read by Python |
| `ZSIGN_BIN` | `zsign` | binary path (tests use a fake script). Must be the store's patched zsign (`backend/zsign/`, built into the backend image): stock zsign ignores `ZSIGN_P12_PASSWORD` and `ZSIGN_ENTITLEMENTS_DIR` |
| `SIGNING_TEAM_ID` | | 10-character Apple team ID of the signing certificate. When set, every app is signed with an entitlements file built from its own entitlements (see *Signing*). When empty, zsign copies the profile's entitlements, which with a wildcard profile gives apps that install but do not launch |
| `SOURCE_ALLOWED_HOSTS` | `` | comma list of hostnames sources AND IPA downloads may be fetched from; anything else is refused |
| `SOURCE_ALLOW_HTTP` | `0` | `1` also allows `http://` source and download URLs (local development only). Otherwise only `https://` is fetched, on every redirect hop |
| `SOURCES_CONFIG` | `` | optional path to a JSON list `[{"name":..,"url":..}]` seeded on startup (optional `"kind"`, `"asset_pattern"`, `"include_prereleases"`, `"auto_sign"`, `"auto_publish"` as in `POST /api/admin/sources`) |
| `GITHUB_TOKEN` | `` | optional GitHub token sent (as `Authorization: Bearer`) only to `api.github.com` when reading releases of GitHub sources. Raises the API limit from 60 to 5000 requests an hour. Never logged or returned. Public repositories only |
| `IOS_BUILDS_URL` | `` | optional https URL of an iOS build table (JSON object `{"22C152": "18.2", …}`) downloaded every `IOS_BUILDS_SYNC_HOURS` and merged over the table bundled with the store, so new iOS releases show their version without a store upgrade. Off when empty. The host must be in `SOURCE_ALLOWED_HOSTS` (same https and redirect checks as sources). The repo's own table is `https://raw.githubusercontent.com/nikpcenicni/ipa-store/main/backend/app/data/ios_builds.json` (host `raw.githubusercontent.com`), regenerated weekly from ipsw.me |
| `IOS_BUILDS_SYNC_HOURS` | `24` | how often `IOS_BUILDS_URL` is downloaded (minimum 1) |
| `SOURCE_SYNC_HOURS` | `6` | sync every source automatically every this many hours (see Sources › Automatic sync); `0` turns automatic sync off ("Sync now" still works) |
| `DEVICE_LIMIT` | `100` | hard block |
| `DEVICE_WARN` | `80` | warning threshold |
| `INSTALL_TOKEN_TTL` | `3600` | seconds, for manifest/IPA links |
| `REG_TOKEN_TTL` | `900` | seconds, for one-time registration token |
| `ENROLL_REQUIRE_SIGNATURE` | `0` | `1` refuses an enrollment whose answer is not signed by an Apple device. `0` accepts it and marks the device `udid_verified: false` for the admins (see *Device registration*) |
| `SESSION_MAX_AGE` | `43200` | seconds a login lasts (minimum 300). Absolute: activity does not extend it, so admin rights and IdP removals apply within this time |
| `APP_TOKEN_MAX_AGE` | `2592000` | seconds a sign-in of the iPhone/iPad app lasts (30 days; minimum 300). Absolute, like `SESSION_MAX_AGE`, and lowering it applies to existing sign-ins. Admin routes are open to an app only for `SESSION_MAX_AGE` after its sign-in (see *App sign-in*) |
| `MDM_ENABLED` | `0` | `1` offers the app sync profile (see *App sync*). Off = every `/api/mdm/*` route answers 404 |
| `MDM_PUSH_CERT_PATH` / `MDM_PUSH_KEY_PATH` | `/certs/mdm-push.pem` / `/certs/mdm-push.key` | the MDM push certificate from identity.apple.com and its unencrypted private key, PEM. Read only by the push module, to connect to Apple |
| `MDM_SYNC_HOURS` | `24` | how often every synced device is asked for its apps (minimum 1), besides after installs and when the app opens |
| `METRICS_TOKEN` | `` | if set, `/metrics` requires `Authorization: Bearer <token>` |
| `RATE_LIMIT_PER_MINUTE` | `30` | requests per client IP per rolling minute to `/auth/*`, `/register/profile` and `/register/udid` together (see *Rate limiting*). `0` disables |
| `EXPIRY_WARN_DAYS` | `30` | the warning about an expiring certificate, profile or MDM push certificate starts this many days before the date (1-365; see *Signing health*) |
| `ASC_ENABLED` | `0` | `1` enables App Store Connect API automation (see below). Off = fully manual portal process |
| `ASC_KEY_ID` | | App Store Connect API key ID |
| `ASC_ISSUER_ID` | | issuer ID of a **team** key; leave empty for an **individual** key |
| `ASC_KEY_PATH` | `/certs/AuthKey.p8` | path to the `.p8` private key (read only by the ASC module) |
| `ASC_BUNDLE_ID` | `*` | bundle identifier of the (wildcard) App ID the profile is created for; must already exist |
| `ASC_CERTIFICATE_ID` | | ASC id of the distribution certificate to put in profiles. Optional: defaults to the certificate generated by the store, else the only valid `DISTRIBUTION` certificate |
| `ASC_AUTO_SYNC` | `1` | when enabled, approving/disabling a device runs `apple_sync` automatically |
| `ASC_PROFILE_NAME` | `ipa-store adhoc` | prefix of generated profile names |
| `ASC_SIGNING_DIR` | `/data/signing` | writable directory for the store-managed `adhoc.mobileprovision` and `dist.p12` |
| `ASC_API_BASE` | `https://api.appstoreconnect.apple.com` | API origin (tests override it) |
| `GOTIFY_URL` / `GOTIFY_TOKEN` | | notifications enabled when both set |
| `SMTP_HOST` `SMTP_PORT` `SMTP_USER` `SMTP_PASSWORD` `SMTP_FROM` `NOTIFY_EMAIL_TO` | | email enabled when `SMTP_HOST` and `NOTIFY_EMAIL_TO` set |
| `SMTP_TLS` | `starttls` | `starttls` (required, certificate verified), `ssl` (implicit TLS, usually port 465) or `none` (plain, only without `SMTP_USER`) |

## Auth

Session = signed cookie (Starlette `SessionMiddleware`, `https_only` when BASE_URL is https, SameSite=Lax) holding
`uid` and the login time `auth_at`. A session older than `SESSION_MAX_AGE` (or without `auth_at`) is cleared and treated
as logged out.

- `GET /auth/login?next=/path` → 302 to IdP. `next` must be a relative path starting with `/` (open-redirect guard).
- `GET /auth/callback` → upserts user (`sub`, `email`, `name`, `is_admin` recomputed every login; `email` is empty unless
  `email_verified` is true, see `OIDC_REQUIRE_EMAIL_VERIFIED`), 302 to `next` (default `/apps`). The session also records
  that the login came from the IdP and, when it is at most 1500 characters, the `id_token` (for `id_token_hint` at logout;
  a larger one is left out so the cookie stays under the browser's 4 KB limit).
- `POST /auth/logout` (header `X-Requested-With: ipa-store` required, else 403) → clears the session,
  `200 {"redirect": str|null}`. The SPA navigates to `redirect`, or to `/` when it is null.
  `redirect` is the IdP's `end_session_endpoint` (from `{OIDC_ISSUER}/.well-known/openid-configuration`; https, or
  http only when the issuer is http) with `post_logout_redirect_uri={BASE_URL}/`, `client_id={OIDC_CLIENT_ID}` and,
  when stored, `id_token_hint`. It is null when `OIDC_RP_LOGOUT=0`, the session was not an OIDC login (dev login, or
  already logged out), the IdP publishes no `end_session_endpoint`, or discovery fails. No other redirect target is ever
  returned. The operator registers `{BASE_URL}/` as a post-logout redirect URI at the IdP.
- `GET /auth/dev-login?email=a@b.c&admin=1&next=/apps` → only when `ALLOW_DEV_LOGIN=1`, else 404.
- `GET /api/me` → `200 {"id":1,"email":"..","name":"..","is_admin":true}` or `401 {"detail":"not authenticated"}`.

All `/api/*` routes require a session, or an app token (see *App sign-in*) (401 otherwise). All `/api/admin/*` require admin (403 otherwise).
All state-changing `/api/*` requests (POST/PUT/DELETE) must also send header
`X-Requested-With: ipa-store` (CSRF guard; 403 if missing).

### App sign-in (iPhone and iPad app)

A native app cannot use the session cookie, so it signs in through the system browser sheet
(`ASWebAuthenticationSession`) and gets an opaque bearer token. It is an OAuth-style code exchange with PKCE (S256)
between the app and the store; the IdP sees the same client and the same `{BASE_URL}/auth/callback` redirect URI as for the
web login, so nothing changes at the IdP.

- `GET /auth/app/config` → `200 {"login": bool}`; no authentication. `login` is false when neither OIDC nor dev login is
  configured. The app calls it to check an address the user typed: a 404 means a store too old for the app.
- `GET /auth/app/login?code_challenge=<43 base64url characters>&state=<16-128 of A-Z a-z 0-9 - _>` → 302 to the IdP
  (400 for a malformed parameter, 503 when OIDC is not configured). Always goes through the IdP, also when the browser has a
  store session. With `ALLOW_DEV_LOGIN=1` and no OIDC configured it signs in a dev user directly (optional `email` and
  `admin=1`, as `/auth/dev-login`; ignored otherwise).
- `GET /auth/callback` for such a login updates the user exactly as for the web, then → 302
  `ipa-store://auth?code=<one-time code>&state=<state>`, or `ipa-store://auth?error=login_failed&state=<state>`. It
  neither creates nor changes the browser's store session. The target is fixed: no redirect URI is accepted.
- `POST /auth/app/token {"code": str, "code_verifier": str, "device_model"?: str}` (no session, no CSRF header) → `200 AppToken`. The code works
  once, for 120 seconds, and only with the verifier whose base64url SHA-256 is the `code_challenge`. Everything else → 400
  `{"detail": "invalid or expired code"}`; a wrong verifier also uses up the code.
  `device_model` (Apple's identifier, such as `iPhone18,1`) only helps to tell sign-ins apart; a malformed one is ignored.
- `POST /auth/app/logout` (`Authorization: Bearer <token>`, `X-Requested-With: ipa-store`) → `204`, ends that token (also
  204 for an unknown one).

`AppToken {"token": str, "expires_at": str, "admin_expires_at": str|null}` (`admin_expires_at` null for non-admins).

The app sends `Authorization: Bearer <token>` on `/api/*`. A request with an `Authorization` header is judged by that
header alone: an invalid, expired or non-Bearer one gets 401 even with a valid session cookie. State-changing requests
still need `X-Requested-With`. `/register/profile` takes only the web session, because enrollment happens in Safari.

Admin rights are only re-read at login, so `/api/admin/*` accepts an app token only within `SESSION_MAX_AGE` of its
sign-in, as for a web login. Afterwards it answers `403 {"detail": "admin sign-in expired"}` (the user routes keep working)
and the app asks the admin to sign in again.

Tokens and codes are stored only as an HMAC keyed from `SESSION_SECRET`, so changing it signs every app out too. A user
keeps at most 10 app sign-ins; a new one drops the oldest.

**Ending sign-ins** (a lost phone). Users end their own, admins anyone's. The app's next request then gets 401. Recorded in
the audit log (`user.app_sign_out`).
- `GET /api/app-sign-ins` → `[AppSignIn]`, those that still work, newest first
- `DELETE /api/app-sign-ins/{id}` → 204 (404 when it is not one of yours)
- `GET /api/admin/users/{id}/app-sign-ins` → `[AppSignIn]` (404 unknown user)
- `DELETE /api/admin/users/{id}/app-sign-ins/{sign_in_id}` → 204 (404 unknown user or sign-in)

`AppSignIn {"id": int, "device_model": str|null, "created_at": str, "last_used_at": str|null, "expires_at": str,
"current": bool}` (`device_model` null for apps before 0.6; `last_used_at` is exact to 10 minutes, null when not used since
the upgrade to 0.6; `current` = the request was made with it, always false for admins' lists and in the browser)

### Rate limiting

Requests to `/auth/*` (login, callback, logout, dev-login, app sign-in), `GET /register/profile` and `POST /register/udid` are
limited in the backend, so it works the same behind Caddy, an ingress or a gateway: at most `RATE_LIMIT_PER_MINUTE`
requests per client IP in any rolling 60 seconds, all of these paths sharing one budget. Beyond it:
`429 {"detail":"too many requests"}` with `Retry-After: <seconds>` (whole seconds until the oldest counted request
leaves the window, at least 1). Rejected requests are not counted and do nothing else. Every other path is unlimited.

The client IP is the **last** (rightmost) `X-Forwarded-For` entry, i.e. the address the proxy in front of the backend
saw, and the TCP peer when there is no such header. A client cannot spoof it, because a proxy appends to the header (or
replaces it). This trusts that the backend is reachable only through that proxy (Compose: the backend publishes no
port; Helm: enable `networkPolicy`). Behind a second proxy, CDN or tunnel, every client shares that hop's address and
therefore one budget.

State is in memory (one backend replica): it resets on restart, holds at most 10000 client IPs (least recently seen
dropped first) and forgets an IP a minute after its last request.

## Device registration

- `GET /register/profile` (session required; 302 to `/auth/login?next=/register` if not logged in)
  → creates a one-time `registration_tokens` row (random 32-byte urlsafe token, TTL `REG_TOKEN_TTL`)
  → `200`, `Content-Type: application/x-apple-aspen-config`,
    `Content-Disposition: attachment; filename="register-device.mobileconfig"`.
  Body: plist with `PayloadType: "Profile Service"`, `PayloadContent: {URL: "{BASE_URL}/register/udid?token=<tok>", DeviceAttributes: [UDID, PRODUCT, VERSION, SERIAL, DEVICE_NAME], Challenge: <tok>}`.
- `POST /register/udid?token=<tok>` (no session — called by iOS itself)
  → body is a PKCS#7-signed blob containing an XML plist; extract the `<?xml … </plist>` slice and parse with plistlib.
  → iOS signs the blob with the identity Apple built into the device. The store verifies that signature against *Apple iPhone
    Device CA* alone (bundled; validity dates ignored, as Apple's documentation says) and then reads only the signed content.
    It also needs `CHALLENGE` to be this token, so an answer recorded from another enrollment does not count. The result is the
    device's `udid_verified`. When it is false the enrollment still goes through and the admins are told, or, with
    `ENROLL_REQUIRE_SIGNATURE=1`, it is refused (400, token not consumed).
  → token must exist and be unexpired (else 400). `UDID` must be 40 hex characters or
    `XXXXXXXX-XXXXXXXXXXXXXXXX` (else 400, token not consumed). Marks token used and records the UDID and
    the `status` it got.
  → a token that is already used: if the UDID matches the one it was used for, this is iOS retrying (the user
    tapped Install again) and the response is the same `301` with the recorded `status`, changing nothing.
    A different UDID → 400.
  → upsert device by UDID (exact, case-insensitive match) and update name/model/os, except when the device belongs to
    another user. Ownership (see *Linking existing devices*):

  | Existing device | Result | `status` in redirect |
  |---|---|---|
  | none | new device, `pending`, owned by the token's user | `pending` |
  | `pending` / `rejected` | reassigned to the token's user, status unchanged | `pending` |
  | approved/disabled, **no owner**, no claim or a claim for this user's email | linked to the token's user, status unchanged, claim removed | `linked` |
  | already owned by the token's user | unchanged | `already-linked` (`pending` if still pending) |
  | owned by another user, or claimed for another email | unchanged (details too); admins notified | `owned-by-other` |

  → responds `301` `Location: {BASE_URL}/register?status=<status>&device=<id>` (iOS requires a 301). iOS opens it in Safari on
    the device itself, so the SPA remembers `device` as the device it runs on. Left out for `owned-by-other`.

Device statuses: `pending`, `approved`, `rejected`, `disabled`. **`approved` + `disabled` count toward the quota** (Apple counts a device for the whole membership year).

## User API

- `GET /api/devices/mine` → `[Device]`
- `PATCH /api/devices/{id}` `{"name": str}` → `Device` — rename one of your own devices (404 for anyone else's). The name is trimmed, control characters become spaces, 1–50 characters (Apple's limit) else 400. It is only stored in the store: the name in the Apple Developer account does not change.
- `GET /api/apps` → `[App]` — only apps with a published version.
- `GET /api/apps/{id}` → `App` (404 if no published version)
- `GET /api/apps/{id}/icon` → the cached icon (`image/png|jpeg|gif|webp`, `Content-Security-Policy: default-src 'none'; sandbox`); 404 if the app has no published version or no cached icon.
  Icons are fetched from the source's `iconURL` after each successful sync, through the same `SOURCE_ALLOWED_HOSTS` / https / redirect checks as IPAs, capped at 1 MiB, and kept only when the bytes are PNG, JPEG, GIF or WebP. Browsers never contact source hosts.
  An app without an `iconURL` (uploaded IPAs, GitHub sources, source entries without one) gets its icon from the IPA
  instead, when it is uploaded or signed (also by *Re-sign all*) and no icon is cached yet (see *Icons from IPAs*).
- `POST /api/apps/{id}/install-link` (optional body `{"device_id": int}`: the registered device it is for, when the client knows; 404 unless it is one of the user's own) → `{"itms_url": "itms-services://?action=download-manifest&url=<urlencoded manifest url>", "manifest_url": "...", "expires_at": "..."}`
  `409 {"detail": "no approved device"}` when the user has no device with status `approved` (admins included: an admin
  without an approved device gets 409 too). The SPA checks `GET /api/devices/mine` first: with no approved device it shows
  *Register this device* (a link to `/register`) instead of Install, and *waiting for approval* when the user only has
  `pending` devices.
  manifest url = `{BASE_URL}/manifest/{app_id}.plist?t=<token>`; token = `app_id.version_id.exp.user_id.device_id.nonce.sig` (`device_id` 0 when unknown; the random `nonce` makes every link unique), sig = urlsafe-base64 HMAC-SHA256 over everything before it with the key
  HMAC-SHA256(SESSION_SECRET, `ipa-store install-token v1`) (a key of its own, not the cookie key).

### Installs
iOS does not let an app see which other apps are installed, so the store records what it delivers, **per registered
device**: when an IPA is downloaded with an install link (`GET /ipas/...`, not `HEAD`), that version counts as installed on
the device. This covers installs from Safari and from the app. The device is, in this order:
1. the link's `device_id`, unless iOS names another model than that device's;
2. the link user's approved device whose model equals the `model/<id>` part of the User-Agent iOS sends for the manifest or
   the IPA, when exactly one does (or, when none does, their only approved device without a recorded model, as imported
   devices have none);
3. without a model in the User-Agent, the user's only approved device.

When that doesn't give exactly one device, nothing is recorded: two devices never share a record. One record per device
and app, the newest wins. Records belong to the device, so they stay with it when it is reassigned. The store never learns
that an app was deleted, or that a started download was cancelled, so the user can correct it.
All three answer 404 for a device that is not the user's own.
- `GET /api/installs?device_id=1` → `[Install]`
- `GET /api/install-device?t=<token of your install link>` → `{"device_id": int|null}`: which of your devices opened the
  link, once iOS has named its model and rule 2 settles it (404 for an invalid link or another user's)
- `PUT /api/installs/{app_id} {"device_id": int, "version_id": int|null}` → 200 `Install`. Marks an app as installed by
  hand; null = an older version than any the store can name. 404 unknown app, or a version that is not one of its
  published, superseded or unpublished ones
- `DELETE /api/installs/{app_id}?device_id=1` → 204 (also when there was none)

`Install {"app_id": int, "version_id": int|null, "version": str|null, "build_version": str|null, "signed_at": str|null,
"installed_at": str}` (`signed_at` = when the downloaded file had been signed; `version_id` null also when that version was
removed; `version` and `build_version` can be set without it, when app sync found a version the store does not have)

**For admins.** `AdminApp.installs` counts the approved devices with a record of the app: `{"devices": int, "synced": int}`,
where `synced` is how many of them reported it through *App sync*; the others are what the store delivered or the user marked.
`GET /api/admin/apps/{id}/installs` → `{"devices": int, "synced": int, "on": [InstalledOn]}` (404 unknown app). `on` names
**only synced devices**, by device name; the rest stay a number.

`InstalledOn {"device_id": int, "device_name": str, "model": str, "user_name": str|null, "user_email": str|null,
"version": str|null, "build_version": str|null, "is_live": bool, "last_sync_at": str}` (`is_live` = it is the published version;
`user_*` null for a device without an owner)

**Which device a browser runs on.** Safari tells a site neither the UDID nor the model, so the SPA works it out: the id it
remembers (chosen by the user, or from `?device=<id>`, which enrollment and the app add to links and the SPA removes from the
address), else the only approved device of this kind (iPhone or iPad) whose screen has this size, else it asks. After an
install without a known device it asks `install-device`. A remembered id only ever selects among the user's own devices.

### App sync (opt-in)
With `MDM_ENABLED=1` a user can install a management profile that lets the store read which of **its own** apps, and which
versions, are on the device. It is a minimal MDM server that knows one command (`InstalledApplicationList`):
- The profile asks for `AccessRights` 256 (*inspect installed applications*) and nothing else. iOS enforces it and refuses
  a later profile with more.
- The command names the bundle IDs of the store's own apps (`Identifiers`), so iOS never reports any other app. Should an
  answer contain another one, it is ignored and not stored or logged.
- Removing the profile (Settings → General → VPN & Device Management) ends it. A device can have one MDM, so a phone managed
  by an employer or school cannot use it.

- `GET /api/mdm/profile` (web session; 302 to the login without one) → `app-sync.mobileconfig`, a new one each time. 404 when
  off; 409 `{"detail": "no approved device"}`; 503 when the push certificate is missing or unusable.
- `PUT /api/mdm/checkin/{token}` and `PUT /api/mdm/server/{token}`: called by iOS, no session. The random token in the profile
  is the credential (stored as an HMAC). The first check-in (`Authenticate`) binds the profile to the registered device with
  the reported UDID, which must be an approved device of the user who downloaded it, else 403 and iOS cancels the
  installation. Afterwards every message must carry that UDID (else 403). A profile not installed within an hour expires.
- `GET /api/app-sync` → `{"available": bool}`: on, and the push certificate can be read. The UIs offer the profile only then.
- `POST /api/devices/{id}/sync` → `202`, asks one of your synced devices for its apps now (404 not yours, 409 not synced). At
  most once a minute per device; sooner is `202` too, and does nothing.

The device is also asked after the profile is installed, about two minutes after each download of an app, and every
`MDM_SYNC_HOURS`. Its answer replaces the install records (see *Installs*) of that device: an app that is there gets the
version it reports, one that is not there loses its record, unless its download started in the last 30 minutes. A copy
from the App Store (`AppStoreVendable`) does not count.

### Icons from IPAs
Only `Payload/<name>.app/Info.plist` and PNG files directly inside `Payload/<name>.app/` are read, in memory; nothing
is extracted to disk or executed, and `embedded.mobileprovision` is never opened. Icon names come from
`CFBundleIcons` and `CFBundleIcons~ipad` (`CFBundlePrimaryIcon` → `CFBundleIconFiles` and `CFBundleIconName`),
`CFBundleIconFiles` and `CFBundleIconFile`; a file matches a name `N` when it is `N.png`, `N@2x.png`, `N@3x.png`, or one of
those with `~ipad` / `~iphone` before `.png` (case-insensitive). The largest matching PNG of at most 1024×1024 pixels
wins. Apple's CgBI PNG variant (as written by Xcode) is converted to a standard PNG: BGRA with premultiplied alpha
becomes RGBA, and the image is re-encoded with a normal zlib stream and fresh CRCs. Limits: at most 64 candidate files,
each at most 2 MiB compressed and uncompressed in the zip, decoded pixel data capped by the image size, and a result of at most 1 MiB.
Anything else (no matching file, interlaced or 16-bit CgBI, broken data) leaves the app without an icon; it never fails
the upload or the signing.

### Reviews and issue reports
Any logged-in user, for apps with a published version (else 404). Text is plain text, trimmed; it is shown as text,
never as HTML.
- `GET /api/apps/{id}/reviews` → `{"summary": RatingSummary, "mine": Review|null, "reviews": [Review]}` (newest first,
  at most 200).
- `PUT /api/apps/{id}/review {"rating": 1-5, "text": str (optional, at most 2000 characters)}` → 200 `Review`.
  One review per user and app; a second PUT replaces it. It records the published version at that moment.
  400 for a rating outside 1-5 or text too long.
- `DELETE /api/apps/{id}/review` → 204 (removes your own review; 404 if none).
- `POST /api/apps/{id}/reports {"kind": ReportKind, "text": str (10-2000 characters)}` → 201 `Report`. Records the
  published version. A user may have at most 10 open reports (409 beyond that). Admins are notified (see
  Notifications).
- `GET /api/reports/mine` → `[Report]` (newest first).

## Install (no session — iOS installd does not send cookies, so access is via signed token)

- `GET /manifest/{app_id}.plist?t=<token>` → `200 application/xml` manifest plist (items[0].assets software-package url = `{BASE_URL}/ipas/{version_id}.ipa?t=<token>`, metadata bundle-identifier, bundle-version, kind=software, title). bundle-identifier is the version's `signed_bundle_id`, else the app's `bundle_id`. Invalid/expired token → 403. Unknown app → 404.
- `GET /ipas/{version_id}.ipa?t=<token>` → signed IPA file (`application/octet-stream`, `Accept-Ranges: bytes`), 403/404 as above.
- Both also answer `HEAD` (iOS sends it before the `GET`): same checks and headers, including `Content-Length`, no body. A `HEAD` of the manifest is not counted in `ipa_store_installs_total`.

## Admin API

```
GET  /api/admin/devices                 → {"devices":[Device+user_email], "quota": Quota}
POST /api/admin/devices/{id}/approve    → 202 {"device":Device,"job_id":int|null,"quota":Quota}
                                          409 {"detail":"device limit reached"} if counted >= DEVICE_LIMIT
                                          job_id null only if there are no published apps
POST /api/admin/devices/{id}/reject     → 200 Device
POST /api/admin/devices/{id}/disable    → 200 Device
GET  /api/admin/devices/export.txt      → Apple batch import file (see below)
POST /api/admin/devices/import          (multipart file=.txt/.csv) → 200 ImportResult
POST /api/admin/devices/import-apple    → 200 ImportResult   (409 when App Store Connect automation is disabled)
POST /api/admin/devices/{id}/assign  {"email": str|null} → 200 Device+user_email+claim_email
PATCH /api/admin/devices/{id}       {"name": str} → 200 Device+user_email+claim_email   (same rules as PATCH /api/devices/{id})
POST /api/admin/devices/assign-bulk   (multipart file=.csv/.txt) → 200 BulkAssignResult
POST /api/admin/resign-all              → 202 {"job_id": int}
GET  /api/admin/signing/status          → SigningStatus   (see Signing health)
PUT  /api/admin/signing/expiry {"certificate_expires_at"?: str|null, "profile_expires_at"?: str|null,
                                "push_certificate_expires_at"?: str|null}
                                        → 200 SigningStatus
GET  /api/admin/jobs?limit=20           → [Job]
GET  /api/admin/jobs/{id}               → Job

GET  /api/admin/audit?action=&actor=&q=&since=&until=&before=&limit=50
                                        → {"items": [AuditEntry], "next_before": int|null}   (see Audit log)
GET  /api/admin/audit.csv?action=&actor=&q=&since=&until=
                                        → text/csv, every matching entry (see Audit log)

GET  /api/admin/users                   → [UserSummary]   (every user, ordered by name then email)

GET    /api/admin/sources               → [Source]
POST   /api/admin/sources  SourceIn     → 201 Source   (400 if a host is not in SOURCE_ALLOWED_HOSTS or the
                                          GitHub repository is not valid; 409 if the source exists). With
                                          `app_id` (link a GitHub repository to an existing app, see below): 400 if
                                          kind is not "github" or the app is a GitHub placeholder, 404 if the app
                                          does not exist, 409 if another GitHub source already feeds it or an
                                          AltStore source has versions of it
PATCH  /api/admin/sources/{id}  {"name"?: str, "auto_sign"?: bool, "auto_publish"?: bool}
                                        → 200 Source (404 unknown source). Only the keys sent are changed; a blank
                                          name is ignored. 400 if the result would have auto_publish without
                                          auto_sign, unless only auto_sign was turned off: that turns auto_publish
                                          off too
DELETE /api/admin/sources/{id}          → 204
POST   /api/admin/sources/{id}/sync     → 200 {"new_versions": int, "not_modified": bool, "auto_sign_jobs": [int]}
                                          auto_sign_jobs = sign jobs queued by the source's auto_sign (else [])
POST   /api/admin/sources/github/preview {url, asset_pattern?, include_prereleases?}
                                        → 200 GithubPreview  (400 invalid repository or host, 404 repository not
                                          found, 502 GitHub error or rate limit). Reads releases, stores nothing
GET    /api/admin/apps                  → [AdminApp]   (every app that has at least one version, by name)
GET    /api/admin/apps/{id}/installs    → on how many devices, and which synced ones (see Installs)
GET    /api/admin/apps/{id}/icon        → the cached icon, as `/api/apps/{id}/icon` but also for unpublished apps;
                                          404 if none is cached
PATCH  /api/admin/apps/{id}  {"replaces_app"?: str|null, "category"?: Category|null, "signing_bundle_id"?: str|null}
                                        → 200 AdminApp (404 unknown app). Only the keys sent are changed.
                                          `replaces_app` names the App Store app this build shares its bundle ID with
                                          (e.g. "YouTube"); blank or null clears it. Trimmed, at most 100 characters
                                          (else 400). The install page then tells users to delete that app first.
                                          `category` sets the app's category, overriding the source's; null goes back
                                          to the source's category. Not a Category → 400.
                                          `signing_bundle_id` signs the app under another bundle ID (zsign `-b`), so
                                          it installs next to the App Store app it conflicts with. Trimmed; blank,
                                          null or the app's own `bundle_id` clears it. Must be a reverse-DNS id: two
                                          or more dot-separated labels of letters, digits and `-`, at most 155
                                          characters (else 400). The `bundle_id` or `signing_bundle_id` of another
                                          app → 409. Changing it signs nothing: the next sign (Sign, re-sign all,
                                          device approval) uses it, and until then `resign_needed` is true.
                                          Recorded in the audit log.
GET    /api/admin/reports?status=open   → [Report]  with "user_email" (status optional: open | resolved; newest first)
POST   /api/admin/reports/{id}/resolve {"note": str|null (at most 1000)} → 200 Report (status resolved; note shown to
                                          the reporter)
POST   /api/admin/reports/{id}/reopen   → 200 Report
DELETE /api/admin/reviews/{id}          → 204 (moderation; recorded in the audit log)
GET    /api/admin/versions?status=new   → [Version+app_name]   (status optional)
POST   /api/admin/versions/{id}/sign    → 202 {"job_id": int}  (download if needed, sign; on success version becomes `signed`)
POST   /api/admin/versions/{id}/publish → 200 Version  (must be `signed`; previous published version of same app → `superseded`)
POST   /api/admin/versions/{id}/unpublish → 200 Version  (409 unless `published` or `superseded`, or while a job signs
                                          it). Status becomes `unpublished`: its install links stop working at once and
                                          the signed file is deleted. It stays in the history, and can be signed and
                                          published again. Without another published version the app leaves the store;
                                          copies on devices are not touched
POST   /api/admin/apps/upload (multipart file=.ipa) → 201 Version (reads Info.plist from zip; status `new`; caches
                                          the IPA's icon when the app has no iconURL and no cached icon)
```

Approve flow: approve device → write audit_log → create `resign_all` sign_job → run in background thread → return 202.
With `ASC_ENABLED=1` and `ASC_AUTO_SYNC=1` the job created is `apple_sync` instead; it chains a `resign_all`
job when it finishes (also when it fails), so every approval still ends in a re-sign. Disabling an approved
device also queues `apple_sync`, which, like every sync, ends in a re-sign.
Operator still must import the export into Apple Portal and replace `PROV_PATH` BEFORE that job is useful; the UI must say so
and offer a "Re-sign all apps" button for after the profile is replaced.

### Audit log

State changes are recorded in `audit_log` (`action` is dotted: `device.approve`, `device.register`, `source.add`,
`version.publish`, `report.resolve`, `resign_all`, ...). Entries hold UDIDs, ids, emails, names, source URLs (without
user info, query or fragment) and counts, never tokens, passwords, keys, certificates or profiles.

Filters (all optional, combined with AND; empty = not set):
- `action`: entries whose action starts with it (`device.` or `device` for every device action, `device.approve` for one).
- `actor`: case-insensitive substring of the acting user's email. Entries without a user never match.
- `q`: case-insensitive substring of `target` or `detail`.
- `since` / `until`: ISO-8601 date (`2026-12-01`) or date-time; a time without an offset is UTC. `since` is inclusive;
  `until` is inclusive, and a date-only `until` covers that whole day. Unparseable → 400.

`/audit` returns newest first (by id). `limit` is clamped to 1–200 (default 50). `before` (an id) returns only older
entries: pass the previous page's `next_before`, which is null on the last page. `/audit.csv` streams every matching
entry, newest first, `Content-Disposition: attachment; filename="audit-log.csv"`, `Cache-Control: no-store`, header row
`id,created_at,actor_email,actor_user_id,action,target,detail`, every cell quoted, `\r\n` line endings. A cell that starts
with `=`, `+`, `-`, `@`, a tab or a carriage return gets a leading `'` so spreadsheets do not run it as a formula (OWASP
CSV injection).

```
AuditEntry {"id": int, "created_at": str, "actor_user_id": int|null, "actor_email": str|null, "actor_name": str|null,
            "action": str, "target": str|null, "detail": str|null}
            actor_email/actor_name null when there is no actor or the user no longer exists
```

### Sources

`SourceIn {"kind": "altstore"|"github" (default "altstore"), "name": str (optional), "url": str,
"asset_pattern": str (default "*.ipa"), "include_prereleases": bool (default false),
"auto_sign": bool (default false), "auto_publish": bool (default false), "app_id": int|null (default null, github
only)}` (`auto_publish` without `auto_sign` → 400)

- **altstore**: `url` is an AltStore-format `source.json`; `name` defaults to the URL. `asset_pattern` and
  `include_prereleases` are ignored. A version's `localizedDescription` becomes `notes` and its `date` (ISO-8601)
  `released_at`. An app's `category` (AltStore 2 sources) is stored as the source category when it is a Category;
  anything else is ignored.
  A version an admin had uploaded (same `version` and `buildVersion`, or the same `version` when the source gives no
  build) is not added again: it is given to the source, keeping its file, signature, status and `uploaded`.
- **github**: for apps published as GitHub release assets without an AltStore source. `url` may be `owner/repo`,
  `github.com/owner/repo` or `https://github.com/owner/repo` (a trailing `.git` or path is dropped); it is stored as
  `https://github.com/{owner}/{repo}` and `name` defaults to `owner/repo`. `api.github.com` must be in
  `SOURCE_ALLOWED_HOSTS` (else 400), and so must `github.com` and the host release downloads redirect to
  (`objects.githubusercontent.com`, and `release-assets.githubusercontent.com` on newer repositories), or signing fails
  at download time.

GitHub sync (`POST /sources/{id}/sync`): `GET https://api.github.com/repos/{owner}/{repo}/releases?per_page=50` with
`If-None-Match` (304 → `not_modified`). Drafts are skipped, and pre-releases unless `include_prereleases`. In each
release, the first asset whose name matches `asset_pattern` (case-insensitive glob) becomes a version: `version` = the
tag without a leading `v`, `build_version` empty, `download_url` = the asset's `browser_download_url`, `size` = the
asset size, `notes` = the release body (max 10000 characters), `released_at` = `published_at`. A version is new when no
version of the source's app has that `download_url`. All versions of a GitHub source belong to one app: on the first
sync a placeholder app with bundle id `github:{owner}/{repo}` and the repository name is created, and its id is the
source's `app_id`. When a version is downloaded for signing, its Info.plist is read: `version` and `build_version` are
set from it (unless that would duplicate another version), and a placeholder app gets the real bundle id and display
name; if an app with that bundle id already exists, the placeholder's versions move to it, it becomes the source's
`app_id` and the placeholder is deleted. Repository descriptions and icons are not fetched; the icon comes from the
IPA (see *Icons from IPAs*).

`Authorization` is sent only to `api.github.com`; `open_stream` drops it on a redirect to another host.

**Linking a repository to an existing app** (`SourceIn.app_id`): gives an app uploaded by hand (or left behind by a
deleted source) updates from a GitHub repository. The source is created with that `app_id` and no placeholder app is
made; the repository's releases become versions of that app on sync, under the same host requirements as any GitHub
source. One app has at most one updating source: linking is refused (409) when another GitHub source already has
that `app_id`, or when versions of the app come from an AltStore source. A placeholder app (`github:…`) cannot be
linked (400). Rules once linked (they apply to every GitHub source whose app is no longer a placeholder, i.e. linked
or already identified):
- When a version is downloaded for signing (and on every sign attempt until it has been signed once), its Info.plist
  `CFBundleIdentifier` must equal the app's bundle id. Otherwise nothing is moved, renamed or merged: the version is
  marked `failed` with the error `release asset is <x>, linked app is <y>`, the sign job fails (and notifies), and the
  app and its other versions are untouched.
- A release that an admin had already uploaded (its sha256, or its Info.plist `version` and `build_version`, equal an
  uploaded version of the app; sync only knows tags and URLs, so this shows when it is downloaded): the uploaded version
  is given to the source, keeping its file, signature, status and `uploaded`, and the release's own entry is removed. The
  sign job goes on with it, and has nothing to sign when it is signed already. This applies to every GitHub source.
- A release equal to a version of **another source** is marked `failed` with `same IPA as version <v> (<build>), not signed
  again` and kept, so the next sync does not add it again. The existing version is not changed. Two releases of the same
  source keep the behaviour above (tag numbers are kept).
- Deleting the source (unlinking) keeps the app and every version; versions fed by it get `source_id` null and are
  listed with the uploads. Linking the same repository again later does not re-add releases whose `download_url` an
  existing version of the app already has.

```
GithubPreview {"repo": "owner/repo", "releases": int, "matching": int,
               "items": [{"tag": str, "version": str, "asset": str, "size": int|null, "published_at": str|null,
                          "prerelease": bool}]}   (newest 5 matching releases, in GitHub's order)
```

#### Automatic sync
With `SOURCE_SYNC_HOURS` > 0 a background thread syncs every source, one after the other, 5 minutes after start-up and
then every `SOURCE_SYNC_HOURS` hours. A round is skipped while any job is `queued` or `running` and tried again 10
minutes later (or after `SOURCE_SYNC_HOURS`, if that is shorter). Each sync is the same as `POST /sources/{id}/sync`
(it sets `last_synced_at` and `last_status`); it also sets `last_auto_sync_at`. Errors are recorded in `last_status`
and never stop the scheduler.

#### Automatic sign and publish
After every sync, manual or automatic, of a source with `auto_sign`: for each app that got new versions in that sync,
if the app's newest version (see Version ordering) is one of them and is `new`, a `sign` job with `auto` = `"sign"`
(or `"publish"` when the source also has `auto_publish`) is queued for it, unless a sign job for that version is
already queued or running. Older new versions are left alone. An `"publish"` job publishes the version once it is
signed, exactly as `POST /versions/{id}/publish` (the previous published version becomes `superseded`; an app's
`replaces_app` does not block it, as it does not block a manual publish), but not when a published version of the app
already sorts above it. Each queued, signed, published, skipped or failed automatic step is notified (see
Notifications) and recorded in the audit log with no actor. `auto_publish` requires `auto_sign`.

Version ordering: wherever the API returns versions of one app "newest first", they are sorted by version number,
highest first, comparing dot- or dash-separated parts numerically when both are numbers (so `2.10.0` > `2.9.3`) and as
text otherwise, then by `build_version` the same way, then by id. A version that was not downloaded yet (`sha256` null)
and has no `build_version` sorts above the other builds of the same version: a source offers it because it is new.

### Linking existing devices

Devices registered in the Apple Developer account before the store existed can be imported and then linked to accounts.

- **Import from a file** (`/devices/import`): the export format below (tab-separated) or comma-separated, with or
  without the header row. Columns: UDID, name, optional platform (rows with a platform other than `ios` are skipped).
  UDIDs must be 40 hex characters or `XXXXXXXX-XXXXXXXXXXXXXXXX`. Imported devices are `approved`, unowned.
- **Import from Apple** (`/devices/import-apple`, needs `ASC_ENABLED=1`): every iOS device of the team;
  Apple `ENABLED` → `approved`, `DISABLED` → `disabled`, unowned.
- UDIDs already in the store are skipped (never changed). Imported devices count toward the quota like any other
  (Apple already counts them); import is not blocked by the limit.
- When at least one device was imported as `approved`, the same follow-up as an approval runs (`apple_sync` with
  automatic sync, else `resign_all` when apps are published) and its id is returned.
- **Link by possession**: the owner registers the phone through `/register` (table above): an unowned device is linked
  to them without another approval.
- **Assign by email** (`/devices/{id}/assign`): if a user with that email (case-insensitive) exists, the device is linked
  now; otherwise a claim is stored and applied when a user with that email next logs in (OIDC or dev login).
  `{"email": null}` removes the owner and any claim. Assigning never changes the device status.
- **Bulk assignment** (`/devices/assign-bulk`): a file of `udid,email` rows (comma- or tab-separated, UTF-8, at most
  1000 rows, optional header row starting with `udid`). Each row is assigned like `/devices/{id}/assign` (linked now, or a
  claim). Rows are skipped, never applied, when the UDID is invalid or not in the store (import it first), the email is
  missing or invalid, the UDID appears earlier in the file, the device already belongs to that user, or it belongs to
  another user (reassign those one at a time). UDIDs match case-insensitively.

```
ImportResult {"imported": int, "skipped": [{"udid": str, "reason": str}], "job_id": int|null, "quota": Quota}
BulkAssignResult {"assigned": int, "claimed": int, "skipped": [{"udid": str, "reason": str}]}   # assigned = linked now, claimed = waiting for first login
```

### Apple export format (`export.txt`)

Tab-separated, UTF-8, `\n` line endings, header row exactly:

```
Device ID\tDevice Name\tDevice Platform
```

then one row per **approved** device: `<UDID>\t<name, tabs/newlines stripped, max 50 chars>\tios`.
`Content-Disposition: attachment; filename="apple-devices.txt"`.

## App Store Connect automation (opt-in)

Only active with `ASC_ENABLED=1`; otherwise these routes return `409 {"detail":"App Store Connect automation is disabled"}`
and the manual portal process applies. Uses the official App Store Connect API with an ES256 JWT
(`aud: appstoreconnect-v1`, lifetime ≤ 20 min); never browser automation.

```
GET  /api/admin/apple/status        → AppleStatus   (always 200, also when disabled)
POST /api/admin/apple/sync          → 202 {"job_id": int}
POST /api/admin/apple/certificate   → 202 {"job_id": int}   409 if P12_PASSWORD is empty
```

`apple_sync` job:
1. List the team's iOS devices (`GET /v1/devices`).
2. Register approved devices Apple does not know (`POST /v1/devices`, platform `IOS`); re-enable approved ones Apple has `DISABLED`;
   disable in Apple the ones disabled here (`PATCH /v1/devices/{id}`). Apple still counts disabled devices.
3. Select the certificate: `ASC_CERTIFICATE_ID`, else the one the store generated, else the team's only valid
   distribution certificate. With none of the first two and no `.p12` on disk (`p12_present` false: neither the
   generated one nor `P12_PATH` exists), the job fails and says to generate a certificate (Admin → Devices) instead of
   suggesting `ASC_CERTIFICATE_ID`: the team's other certificates' private keys are not in the store. Devices are still
   registered (step 2). Several certificates and a `.p12` present → fails and lists them for `ASC_CERTIFICATE_ID`.
   The selected certificate's `expirationDate` and `serialNumber` are read (`GET /v1/certificates/{id}`) and stored for
   the expiry warning; a failure there is logged and does not stop the sync.
4. Create a new `IOS_APP_ADHOC` profile (`POST /v1/profiles`) for bundle id `ASC_BUNDLE_ID`, the selected certificate
   and every device approved here; write `profileContent` atomically to `{ASC_SIGNING_DIR}/adhoc.mobileprovision` (0600).
5. Delete the previous store-managed profile (`DELETE /v1/profiles/{id}`). Profiles the store did not create are never touched.
6. Chain `resign_all` when any version is published.

`apple_certificate` job: generate an RSA-2048 key and CSR in memory → `POST /v1/certificates` (`DISTRIBUTION`) →
write key + certificate as a `.p12` encrypted with `P12_PASSWORD` to `{ASC_SIGNING_DIR}/dist.p12` (0600) →
chain `apple_sync` (new profile with the new certificate) → `resign_all`. The private key exists only inside that `.p12`.
Old certificates are not revoked automatically (Apple allows only a few active distribution certificates; revoke old ones in the portal).

Signing paths: when `ASC_ENABLED=1` and a managed file exists in `ASC_SIGNING_DIR`, the signer uses it instead of
`P12_PATH` / `PROV_PATH`. Key, certificate, profile contents and tokens are never logged or returned by the API.

```
AppleStatus {"enabled": bool, "auto_sync": bool, "configured": bool, "issues": [str],
             "certificate": {"id": str|null, "serial": str|null, "expires_at": str|null, "managed": bool,
                             "p12_present": bool},
             "profile": {"id": str|null, "name": str|null, "expires_at": str|null, "device_count": int|null, "managed": bool},
             "last_sync_at": str|null, "last_error": str|null}
```

## Signing health

Expiry dates of the distribution certificate and the Ad Hoc profile, and whether the profile changed since the
published apps were signed. Python never reads the certificate or profile files for this: dates come from the App Store
Connect API or from the operator, and change detection uses `os.stat` only.

```
SigningStatus {"warn_days": int,                      # EXPIRY_WARN_DAYS
               "certificate": SigningExpiry, "profile": SigningExpiry,
               "push_certificate": SigningExpiry|null,  # of app sync; null while MDM_ENABLED is off
               "profile_present": bool,               # the profile the signer uses exists
               "profile_changed": bool,
               "last_resign_at": str|null}            # finished_at of the newest succeeded resign_all job
SigningExpiry {"expires_at": str|null, "source": "apple"|"manual"|null,
               "apple_expires_at": str|null, "manual_expires_at": str|null,
               "days_left": int|null, "warning": bool, "expired": bool}
```

- `apple_expires_at` (only with `ASC_ENABLED=1`): the certificate's `expirationDate` as App Store Connect returned it
  when the store generated the certificate or when `apple_sync` used it for the profile (`GET /v1/certificates/{id}`),
  and the profile's `expirationDate` from `POST /v1/profiles`, but only while the store-managed profile file exists
  (the signer uses it then). Otherwise null.
- `manual_expires_at`: the date the operator entered with `PUT /api/admin/signing/expiry`. Each key sent is changed:
  an ISO-8601 date (`2027-03-01`, taken as 00:00 UTC) or date-time (with an offset, else UTC), or `null` to clear it.
  Keys not sent are kept. Anything else → 400. Recorded in the audit log (`signing.expiry`).
- `push_certificate` is the MDM push certificate. Its date is always entered by the operator: the store reads that file only to
  connect to Apple (`apple_expires_at` is always null).
- `expires_at` = `apple_expires_at` when known, else `manual_expires_at`; `source` says which (`null` when neither).
- `days_left` = whole days until `expires_at`, rounded down (negative once past); `expired` = `expires_at` is past;
  `warning` = `days_left <= warn_days` (also true when expired). All null/false without a date.
- `profile_changed`: every sign records the profile file's `st_mtime_ns` and `st_size` (taken just before zsign runs)
  on the version. True when at least one **published** version was signed with a profile whose recorded stat differs
  from the current file's. False when no version is published, when the profile file is missing, and for versions
  signed before this was recorded (upgrades from 0.3.0 and earlier: the check starts with the next sign or re-sign).
  A successful **Re-sign all apps** clears it.
- Notifications (see *Notifications*): a background check runs at start-up and then once a day. For each date it
  sends one message per threshold reached: `EXPIRY_WARN_DAYS`, 7 and 1 days left (only those ≤ `EXPIRY_WARN_DAYS`),
  and expired. What was sent is stored per date, so restarts do not repeat a message and a new date (renewal, or
  a changed manual date) starts again. Nothing is recorded while no notification channel is configured.

## Shapes

```
Quota   {"counted": int, "limit": int, "warn_at": int, "warning": bool, "blocked": bool}
Device  {"id","udid","app_sync": {"last_sync_at": str|null}|null,"name","model","os_version","ios_version","serial","status","udid_verified": bool|null,"user_id","created_at","approved_at"}
        udid_verified = its last enrollment was signed by an Apple device; null = imported, or enrolled before 0.6
        app_sync = null unless the app sync profile is installed; only in GET /api/devices/mine
        os_version = the build the device reported at enrollment (e.g. "22C152"); ios_version = its version from the
        build table (e.g. "18.2"), null when the build is unknown or missing
        admin list adds "user_email" (null = unowned) and "claim_email" (pending assignment, else null)
App     {"id","bundle_id","name","developer","icon_url","description","replaces_app": str|null,
         "category": Category|null, "published_version": Version|null}
        category = the admin's category, else the source's, else null
        App also has "rating": RatingSummary
RatingSummary {"average": float|null (one decimal), "count": int, "histogram": {"1": int, ..., "5": int}}
Review  {"id","app_id","rating","text": str|null,"version": str|null,"author": str,"created_at","updated_at","mine": bool}
        author = the user's name, else the part of their email before "@" (never the full email)
Report  {"id","app_id","app_name","version": str|null,"kind","text","status","admin_note": str|null,
         "created_at","resolved_at": str|null}   (admin list adds "user_email")
ReportKind ∈ wont-install | crashes | feature-broken | outdated | other
Category ∈ developer | entertainment | games | lifestyle | other | photo-video | social | utilities
        (AltStore's set; the UI labels them Developer, Entertainment, Games, Lifestyle, Other, Photo & Video,
        Social, Utilities)
        icon_url = "/api/apps/{id}/icon" when an icon is cached, else null (never the source's URL)
Version {"id","app_id","version","build_version","status","size","sha256","source_id","download_url","created_at","signed_at","error"}
        status ∈ new | downloading | signing | signed | published | superseded | unpublished | failed
Version also has "uploaded" (bool: an admin uploaded its file, also when a source has taken it over since) and "notes" (str|null: release notes from the source) and "released_at" (str|null)
        and "signed_bundle_id" (str|null): the bundle ID its signed file carries (null = not signed yet, or signed
        before this field existed, which means the app's bundle_id)
Source  {"id","name","url","last_synced_at","last_status","etag","kind","asset_pattern","include_prereleases","app_id",
         "auto_sign": bool, "auto_publish": bool, "last_auto_sync_at": str|null, "next_auto_sync_at": str|null}
        kind ∈ altstore | github; asset_pattern null and include_prereleases false for altstore; app_id null unless github
        last_auto_sync_at = the last sync by the scheduler; next_auto_sync_at = when the scheduler's next round is due
        (the same for every source; null when SOURCE_SYNC_HOURS=0 or before the scheduler started)
        (a GitHub source's app_id is its placeholder app, or the app it was linked to with SourceIn.app_id)
AdminApp {"id","bundle_id","name","developer","icon_url","description","replaces_app": str|null,
          "category": Category|null, "source_category": Category|null, "category_override": bool,
          "installs": {"devices": int, "synced": int},
          "source_ids": [int|null], "versions": [Version], "signing_bundle_id": str|null, "resign_needed": bool}
        category as in App; category_override = the admin set it
        signing_bundle_id = the bundle ID override (null = sign with bundle_id); resign_needed = a signed or published
        version's signed file carries another bundle ID than the one the next sign would use
        icon_url = "/api/admin/apps/{id}/icon" when cached, else null; versions newest first (see Version ordering);
        source_ids = the sources it belongs to: those of its versions, plus the GitHub source linked to it. `[null]` only
        when no source feeds it (uploads). An uploaded app a source feeds is listed under that source alone
UserSummary {"id","email","name","is_admin","created_at","last_login_at",
             "devices": {"pending": int, "approved": int, "rejected": int, "disabled": int},
             "app_sign_ins": int}
Job     {"id","kind","status","target_version_id","created_at","started_at","finished_at","log","error",
         "auto": "sign"|"publish"|null}
        kind ∈ sign | resign_all | apple_sync | apple_certificate ; status ∈ queued | running | succeeded | failed
        auto = queued by source automation (see Automatic sign and publish), null when started by an admin
```

Timestamps are ISO-8601 UTC strings.

## Signing

`ZSIGN_P12_PASSWORD=$P12_PASSWORD {ZSIGN_BIN} -f -k $P12_PATH -m $PROV_PATH [-b <signing_bundle_id>] [-e <entitlements.plist>] -o <storage>/signed/<version_id>.ipa <storage>/raw/<sha256>.ipa`
via `subprocess.run([...], shell=False, timeout=600, env=...)`.

The password goes in zsign's environment (`ZSIGN_P12_PASSWORD`, set only when `P12_PASSWORD` is not empty, and removed
from the inherited environment otherwise), never on its command line, so other processes cannot read it from
`/proc/<pid>/cmdline` or `ps`. Stock zsign only accepts `-p`; the store's image carries a zsign patch
(`backend/zsign/p12-password-env.patch`) that reads the variable when `-p` is not given. The job log redacts the
password as `***`, and a failed sign with a password set adds a hint that `ZSIGN_BIN` must be the patched zsign.

`-b` is passed when the app has a `signing_bundle_id`. zsign then sets the main app's `CFBundleIdentifier` to it and,
in every nested `.app` / `.appex` Info.plist, replaces each occurrence of the original id in `CFBundleIdentifier`,
`WKCompanionAppBundleIdentifier` and `NSExtension.NSExtensionAttributes.WKAppBundleIdentifier` with the new one
(`com.orig.app.widget` becomes `<new>.widget`). The store computes the same ids for the entitlements below. A nested
bundle whose id is not prefixed by the new main id afterwards is reported in the job log, because iOS refuses to install
it. The signed version records the id in `signed_bundle_id`, and the install manifest uses it. With a new bundle ID the
app loses its data link to the App Store app and every capability tied to the original id: Google sign-in and other
URL-scheme or OAuth redirects registered for it, keychain sharing, push, App Groups, associated domains (universal
links), iCloud. The admin UI says so.

`-e` is passed when `SIGNING_TEAM_ID` is set. The file is built from the entitlements in the code signature of the
app's main executable (`CFBundleExecutable`, arm64 slice of a fat binary), never from the profile:
`application-identifier` = `TEAMID.<bundle id>`, `com.apple.developer.team-identifier` = `TEAMID`,
`keychain-access-groups` moved from the original team to `TEAMID` (plus `com.apple.token` if the app had it; default
`TEAMID.<bundle id>`), `get-task-allow` = false. `<bundle id>` is the id the bundle is signed under, so the
`signing_bundle_id` when one is set. Every other key (App Groups, push, iCloud, associated domains,
WeatherKit, `com.apple.security.hardened-process.*`, ...) is dropped, because a wildcard App ID cannot grant it; the
job log lists what was dropped. An unreadable binary falls back to this minimal set. App extensions and nested apps
get their own file, built the same way from their own binary and (rewritten) bundle id, in a directory passed as
`ZSIGN_ENTITLEMENTS_DIR` (`<dir>/<bundle id>.plist`); the store's zsign patch
(`backend/zsign/per-bundle-entitlements.patch`) signs each bundle with its file and logs
`>>> Entitlements: <bundle id> (per bundle)`, and the job log warns when that line is missing (stock zsign).
Python checks only `os.path.exists` on cert paths. Re-sign of a published version replaces the signed file
atomically (write to temp, `os.replace`).

## Health and version

`GET /healthz` → `200 {"ok": true, "version": str}`. No authentication. `version` is the semantic version baked into
the image at build time (`APP_VERSION` build argument): `X.Y.Z` for releases, `X.Y.Z+main.<sha>` for builds of `main`,
`0.0.0+dev` for local runs. It is informational; nothing branches on it.

## Metrics (`GET /metrics`, Prometheus text)

`ipa_store_build_info{version="..."} 1`, `ipa_store_devices{status="..."}`, `ipa_store_device_quota_used`, `ipa_store_apps_published`,
`ipa_store_sign_jobs_total{kind,status}`, `ipa_store_source_sync_total{result}`, `ipa_store_installs_total` (manifest hits),
`ipa_store_rate_limited_total{route}` (requests refused with 429; `route` ∈ `auth` | `register`).

## Notifications

Events: device registered (pending), device approved, sign job failed, resign-all finished, new versions detected,
issue reported for an app, a new version queued for automatic signing, automatically signed, automatically published
or not published (a newer version is already live), certificate, profile or MDM push certificate expiring or expired (see *Signing health*).
Fire-and-forget; failures logged, never raise.

# 6. Operations

## What to back up
| Data | Where | Importance |
|---|---|---|
| SQLite database | `/data/store.db` (`data` volume / `*-data` PVC) | **critical**: users, devices, approvals, versions, audit log |
| IPAs | `/storage/raw`, `/storage/signed` (`storage` volume / PVC) | nice to have: raw IPAs can be re-uploaded or re-synced, signed ones regenerated |
| `dist.p12` + password, Apple account access | offline / password manager | **critical** |
| App Store Connect API key (`AuthKey.p8`), and `/data/signing` if the store generated the certificate | password manager / included in the data volume backup | **critical** when automation is on |
| `mdm-push.pem` + `mdm-push.key`, and which Apple Account made them (with [app sync](11-app-sync.md)) | password manager | **critical** when app sync is on: a new certificate instead of a renewed one means every user installs the profile again |
| `.env` or values + Secrets | host / your secret store | important |

### Back up (Docker Compose)
```bash
cd /opt/ipa-store/docker
docker compose exec backend python -c \
  "import sqlite3; s=sqlite3.connect('/data/store.db'); d=sqlite3.connect('/data/backup.db'); s.backup(d); d.close()"
docker compose cp backend:/data/backup.db ./store-$(date +%F).db
docker compose exec backend rm /data/backup.db
docker compose cp backend:/storage ./storage-$(date +%F)          # optional
```
Run it nightly from cron and copy the files off the host (restic, rclone, borg, ...).

### Back up (Kubernetes)
```bash
kubectl -n ipa-store exec deploy/ipa-store-backend -- python -c \
  "import sqlite3; s=sqlite3.connect('/data/store.db'); d=sqlite3.connect('/tmp/backup.db'); s.backup(d); d.close()"
kubectl -n ipa-store cp ipa-store/$(kubectl -n ipa-store get pod -l app.kubernetes.io/component=backend -o name | cut -d/ -f2):/tmp/backup.db ./store-$(date +%F).db
```
Volume snapshots (Velero, CSI snapshots) work too.

### Restore
```bash
docker compose stop backend
docker compose cp ./store-2026-01-01.db backend:/data/store.db
docker compose run --rm --no-deps --user 0 --entrypoint chown backend 10001:10001 /data/store.db
docker compose start backend
```

## Upgrades
Versions follow [semantic versioning](../../CONTRIBUTING.md#versioning): `X.Y.Z`.
- **Patch** (`0.4.1` → `0.4.2`): fixes only. Upgrade without reading further.
- **Minor** (`0.4.x` → `0.5.0`): new features; existing configuration keeps working. Before 1.0.0 a minor release may also contain breaking changes: they are listed first in the release notes, marked **Breaking**, with the steps to take.
- **Major** (`1.x` → `2.0.0`, from 1.0.0 on): breaking changes. Upgrade one major version at a time and follow the notes.

Check the running version with `curl -fsS https://ipa.example.com/healthz`. Read [CHANGELOG.md](../../CHANGELOG.md) for every version between yours and the target, and back up first.

Docker Compose:
```bash
cd /opt/ipa-store && git fetch --tags && git checkout vX.Y.Z      # compose file and docs for that release
cd docker && $EDITOR .env                                           # IPA_STORE_VERSION=X.Y.Z, plus any new settings
docker compose pull backend frontend && docker compose up -d        # or `up -d --build` if you build from source
docker compose ps && curl -fsS https://ipa.example.com/healthz     # "version": "X.Y.Z"
```
Kubernetes:
```bash
helm upgrade ipa-store oci://ghcr.io/nikpcenicni/charts/ipa-store --version X.Y.Z -n ipa-store -f my-values.yaml
helm test ipa-store -n ipa-store
```
To roll back, restore the backup taken before the upgrade and return to the previous version (`IPA_STORE_VERSION`, or `helm rollback`). A newer version may have added database tables; older versions ignore them.

Database tables are created on start-up; schema changes that need more than a new table are breaking changes and come with upgrade steps. Take a backup before every upgrade anyway.

Jobs that were `queued` or `running` when the backend stopped are marked **failed** on start. Re-run them from the UI.

## Yearly renewals
| Item | Lifetime | What to do |
|---|---|---|
| Apple Distribution certificate | 1 year | New CSR → new certificate → new `dist.p12` ([02](02-apple-signing.md)). Edit the Ad Hoc profile to use the new certificate and download it. Replace **both** files, update `P12_PASSWORD` if it changed, restart the backend, then **Re-sign all apps**. |
| Ad Hoc profile | 1 year (or until the certificate expires) | Edit → Save → Download → replace → **Re-sign all apps** |
| MDM push certificate (only with app sync) | 1 year | **Renew** it at identity.apple.com with the **same Apple Account** and replace the file ([11](11-app-sync.md#renewing-every-year)). Enter its new date in the store, which then [warns you](#expiry-warnings) next year. |
| Apple Developer membership | 1 year | At renewal Apple lets you remove devices to free slots. Disable those devices in the store **before** renewing, and remove them in the portal during renewal. |
| Let's Encrypt | 90 days | Automatic (Caddy / cert-manager). Check `docker compose logs caddy` or `kubectl get certificate`. |

Apps installed on phones stop launching when the profile they were signed with expires. Renew a couple of weeks early, re-sign, and ask users to reinstall.

With App Store Connect automation: **Generate distribution certificate** replaces the first row's manual work (then revoke the old certificate in the portal), and **Sync with Apple now** replaces the second.

### Expiry warnings
The store warns before the certificate, the profile or (with app sync) the MDM push certificate expires, on every admin page and through notifications.
- **Where the dates come from.** With App Store Connect automation, from Apple: the certificate's date when the store generates it or a sync uses it, the profile's date when a sync creates it. Without automation, enter them in **Admin → Devices → Certificate and profile expiry**: the *Expires* dates of the certificate and the profile in the Apple Developer Portal (Certificates, Identifiers & Profiles). The store never opens the files to find them. Enter the new dates after every renewal; Apple's dates win over entered ones.
- **MDM push certificate.** With app sync on, the same form has a field for it. Apple has no API for this date, so always enter it: identity.apple.com lists it, or `openssl x509 -in mdm-push.pem -noout -enddate`.
- **Banner.** From `EXPIRY_WARN_DAYS` (30) days before a date, admin pages show a yellow banner, red once it has passed, with a link to these steps.
- **Notifications** (Gotify or email, see [Notifications](#notifications)): one message at 30, 7 and 1 days before each date and one when it has passed. Restarts don't repeat them, and a new date starts again.
- **Profile changed.** After you replace the profile file, admin pages show *The provisioning profile changed since the last re-sign* with a **Re-sign all apps** button until every published app has been signed with the new file. The store compares the file's modification time and size with those recorded at signing (it never reads the file). Apps published before upgrading to this version are compared from their next sign or re-sign on.

## Device quota
- Approved **and** disabled devices count toward `DEVICE_LIMIT` (100). Apple only frees slots at membership renewal.
- Approval is refused at the limit (HTTP 409). A warning shows from `DEVICE_WARN` (80).
- Reject unknown pending devices. Rejected devices do not count.
- Imported devices ([first run 5.8](06-first-run.md#58-devices-already-registered-with-apple)) count too; an import is never blocked by the limit, so a team already over 100 shows *blocked* until renewal.

## Device ownership
- **Admin → Devices** shows *Unassigned* for devices with no owner and *will link to …* for a pending email assignment.
- **Assign** moves a device to another account or, with an empty email, unassigns it. It never changes the device's status, so no re-sign is needed.
- **Assign owners** (under *Import existing devices*) takes a `udid,email` file. It never moves a device that already has an owner; use **Assign** on that device instead.
- Every import, assignment and link is in the audit log (`device.import`, `device.assign`, `device.unassign`, `device.link`).

## Installed apps
- The store records which version it delivered to which registered device, and users can correct it. **Admin → Sources → an app** shows on how many approved devices it is. Devices with [app sync](11-app-sync.md) are listed by name, with the version they reported; the others are only counted, because an app may have been deleted since.
- Records belong to the device: they stay with it when it moves to another account.

## Uploads and sources
- An app you upload by hand is listed under **Manual uploads** until a source feeds it: an AltStore source that lists its bundle ID, or a GitHub repository linked to it or found to be the same app. From then on it is listed under that source only, the source's automation applies to its new versions, and the versions you uploaded are marked **Uploaded**.
- Deleting the source moves the app, with every version, back to **Manual uploads**.

## Automatic source sync
- Every source is synced 5 minutes after start-up and then every `SOURCE_SYNC_HOURS` (Helm `config.sourceSyncHours`, 6 by default). A round is skipped while any job is queued or running and tried again 10 minutes later. `0` turns it off; **Sync now** always works. The source page shows the last automatic sync and when the next one is due.
- Sources with **Sign new versions automatically** queue a sign job for the newest new version of each app after a sync; with **Publish them once signed** too, the version goes live when signing succeeds, exactly like **Publish**. Failed jobs are notified as usual.

## Device names and iOS versions
- Users can rename their own devices on **My devices**, and admins any device with **Rename** in **Admin → Devices**. Names are up to 50 characters (Apple's limit) and only change in the store: the name in the Apple Developer account stays as it is. New names are used in the Apple import file for devices not yet in the portal.
- Devices report a build number when they register (for example `22C152`). The store shows the matching version (`iOS 18.2`) from a table bundled with each release, and the raw build when it doesn't know it.
- To pick up new iOS releases between store upgrades, set `IOS_BUILDS_URL` (Helm `config.iosBuildsUrl`) to `https://raw.githubusercontent.com/nikpcenicni/ipa-store/main/backend/app/data/ios_builds.json` and add `raw.githubusercontent.com` to `SOURCE_ALLOWED_HOSTS`. The store downloads it at start-up and every `IOS_BUILDS_SYNC_HOURS` (24 by default) and keeps the last good copy in the storage volume. A weekly GitHub workflow regenerates that file from ipsw.me.

## Monitoring
`GET /metrics` (Prometheus text). Caddy only answers it from private addresses. Set `METRICS_TOKEN` to require a bearer token as well.

> **Behind another proxy or tunnel** (a second reverse proxy, Cloudflare Tunnel, a load balancer), every request reaches Caddy from a private address, so the address check lets everyone through. Set `METRICS_TOKEN`, or tell Caddy which proxy to trust so it sees the real client address:
>
> ```caddyfile
> {
> 	servers {
> 		trusted_proxies static 10.0.0.0/8   # your proxy's addresses
> 	}
> }
> ```

| Metric | Meaning |
|---|---|
| `ipa_store_devices{status}` | devices by status |
| `ipa_store_device_quota_used` | counted devices (approved + disabled) |
| `ipa_store_apps_published` | apps with a published version |
| `ipa_store_sign_jobs_total{kind,status}` | sign / resign_all jobs |
| `ipa_store_source_sync_total{result}` | ok / not_modified / error (in-memory, resets on restart) |
| `ipa_store_installs_total` | manifest downloads (in-memory) |
| `ipa_store_rate_limited_total{route}` | requests to `/auth/*` (`auth`) or `/register/*` (`register`) refused with 429 (in-memory) |

Suggested alerts:
```yaml
- alert: IpaStoreSignJobFailed
  expr: increase(ipa_store_sign_jobs_total{status="failed"}[1h]) > 0
- alert: IpaStoreDeviceQuotaHigh
  expr: ipa_store_device_quota_used >= 80
- alert: IpaStoreDown
  expr: up{job=~".*ipa-store.*"} == 0
  for: 5m
```

## Notifications
Admins can be notified on: device registered (pending), device approved, device linked by enrolling, or enrolled by someone who doesn't own it, sign job failed, re-sign-all finished, new versions detected, versions signed or published automatically (or not), problem reported by a user, certificate or profile expiring or expired ([expiry warnings](#expiry-warnings)).
- Gotify: `GOTIFY_URL` + `GOTIFY_TOKEN` (an *application* token). The Compose profile `gotify` runs a server.
- Email: `SMTP_HOST`, `SMTP_PORT`, `SMTP_TLS`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `NOTIFY_EMAIL_TO`. `SMTP_TLS=starttls`
  (default, port 587) and `ssl` (port 465) verify the server certificate and fail rather than fall back to plain text.
  `none` is for an unauthenticated relay on a trusted network and refuses `SMTP_USER`.

Failures to notify are logged and never block the action.

## Logs and audit
- `docker compose logs backend` / `kubectl logs deploy/ipa-store-backend`: the `P12_PASSWORD` value is always redacted.
- Enrollments, approvals, rejections, disables, renames, imports and assignments, signing, publishing, re-signs,
  source changes, App Store Connect jobs and report moderation are written to the audit log. **Admin → Audit** lists
  them newest first, with filters for the action (`device.` for every device action, `device.approve` for one), the
  actor's email, text in the target or detail (a UDID, an id, a URL) and a date range in UTC, and **Load more** for older
  entries. **Download CSV** exports every entry matching the filters (`GET /api/admin/audit.csv`); cells that a
  spreadsheet would run as a formula start with `'`.
- Unpublishing (`version.unpublish`) and app sync profiles being installed or removed (`device.app_sync_on`,
  `device.app_sync_off`) are recorded too. What app sync finds on a device is not.
- Entries never hold tokens, passwords, keys, certificates or profiles. Source URLs are recorded without user info
  or query string.

## Rate limiting
The backend limits `/auth/*` (login and callback), `/register/profile` and `/register/udid` to `RATE_LIMIT_PER_MINUTE`
requests per client IP per rolling minute (default 30, Helm `config.rateLimitPerMinute`; `0` turns it off). Beyond it
the client gets `429 Too Many Requests` with `Retry-After`, and `ipa_store_rate_limited_total{route}` goes up. A login
is two requests, one in the iPhone and iPad app four, and an enrollment two or three, so people are not affected; it slows down scripted guessing.

- It works the same with Compose and Kubernetes, because the backend does it, not the proxy.
- The client IP is the last `X-Forwarded-For` entry, the address Caddy or your ingress saw. That is only right while
  nothing else can reach the backend: with Compose the backend publishes no port; with Helm enable `networkPolicy`.
- Behind a second proxy, CDN or tunnel (Cloudflare, a load balancer that is not your ingress), every user shares the
  address of that hop, and so one budget. Raise the limit if logins start to fail with 429 there.
- The counts are in memory: a restart resets them.
- With ingress-nginx you can add a coarse limit for all paths too (`ingress.annotations`, see the commented example
  in `values.yaml`).

## Security checklist
- [ ] `ALLOW_DEV_LOGIN=0` (Helm: `config.allowDevLogin: false`)
- [ ] `BASE_URL` is https; HSTS header present
- [ ] `.env` is `chmod 600`; the certs directory is `0700`, owned by uid 10001
- [ ] Only intended users can log in at the IdP (group or flow restriction)
- [ ] `/metrics` not reachable from the internet
- [ ] `RATE_LIMIT_PER_MINUTE` is not `0`, and the backend is reachable only through the proxy (Helm: `networkPolicy.enabled`)
- [ ] Look through Admin → Audit now and then for approvals, assignments and sources you do not recognise
- [ ] `APP_TOKEN_MAX_AGE` fits you: someone removed at the IdP keeps using the iPhone and iPad app until it runs out
- [ ] Backups are taken **and** a restore has been tested

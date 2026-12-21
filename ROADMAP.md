# Roadmap

Self-hosted iOS **Ad Hoc** app store for a small private group (fewer than 20 users).

## Principles (non-negotiable)

1. **Ad Hoc distribution only.** No Enterprise certificates, no shared or leaked certificates.
2. **Re-sign every published app whenever a device is approved.** The provisioning profile embeds the device list. An IPA signed with an older profile will not install on a newly added device.
3. **Apple Developer Portal automation is opt-in.** By default device import, profile regeneration and certificate export are done by a human. With `ASC_ENABLED=1` the store does them through the official App Store Connect API (never browser automation), and the manual path keeps working.
4. **Signing material lives outside the repository.** The application only knows the *paths* of the `.p12` and `.mobileprovision` and never reads their contents; the signing tool does. The single exception is the opt-in App Store Connect module, which reads the API key and writes the profile and `.p12` it obtains from Apple.
5. **Login and device enrollment are decoupled.** OIDC login issues a one-time registration token, which is embedded in the enrollment profile URL. The device reports its UDID with that token, never with a session.
6. **Respect Apple's device quota.** Approval is blocked at 100 counted devices, with a warning at 80. Disabled devices still count until the membership year renews.

## Architecture

```
iPhone / browser ──HTTPS──> reverse proxy (Caddy, or Kubernetes Ingress / Gateway)
                              ├─ /api /auth /register/profile /register/udid /manifest /ipas /healthz ──> backend (FastAPI + SQLite + zsign)
                              └─ everything else ──> frontend (React SPA on nginx)
```

The HTTP contract is in [docs/api-contract.md](docs/api-contract.md).

## Status

### Milestone 1: MVP (done)
- [x] Backend: data model, OIDC login (Authlib), admin role from a claim, CSRF header guard
- [x] Enrollment: `.mobileconfig` profile service, one-time token, UDID callback, pending devices
- [x] Admin devices: approve / reject / disable, quota (100 hard, 80 warn), Apple batch-import export
- [x] Signing: zsign wrapper, job runner, automatic re-sign-all on approval, manual re-sign-all
- [x] Sources: AltStore-format sync with ETag and SHA-256 dedupe, host allowlist, manual IPA upload
- [x] Install: signed, expiring manifest and IPA links, `itms-services://` install page
- [x] Observability: Prometheus `/metrics`, Gotify and SMTP notifications
- [x] Frontend: Register, Apps, Install, Admin Devices, Admin Sources (mobile-first, dark mode)
- [x] Admin redesign: sidebar with People, Devices (filters, unassigned section) and Sources as folders (apps with all versions, newest first; sign the newest)
- [x] GitHub release sources for apps without an AltStore source.json (optional `GITHUB_TOKEN`)
- [x] Docker Compose + Caddy (automatic Let's Encrypt), optional Authentik and Gotify profiles
- [x] Helm chart (Ingress or Gateway API, ServiceMonitor, NetworkPolicy, `helm test`)
- [x] Smoke test, Apple export validator, pre-launch checklist, operator and install guides
- [x] End-to-end browser tests in CI: Playwright (Chromium) against the real backend (dev login, fake zsign) and the built frontend, run directly rather than through the compose stack (`e2e/`)
- [x] Semantic versioning: single `VERSION`, changelog, tag-driven release of images, Helm chart (OCI) and GitHub release

### Milestone 2: verify against real systems (done)
Each item was implemented and first exercised only with fakes. Closing this milestone is the condition for **1.0.0** ([versioning](CONTRIBUTING.md#versioning)). The items were verified against the v0.3.0 Helm deployment on a homelab Kubernetes cluster. The App Store Connect certificate limit error (Milestone 2b) is still pending validation and does not block 1.0.0.

| Status | Item | How to close it |
|---|---|---|
| [x] | Real zsign build in `backend/Dockerfile` | Build the image; run `zsign -v`; sign a real IPA |
| [x] | Real signing with an Apple Distribution certificate | Sign, install on a registered iPhone |
| [x] | OIDC login against a live IdP | Authentik and Keycloak walkthroughs in [docs/install](docs/install/); admin and non-admin user |
| [x] | Apple batch-import file format | Compare `apple-devices.txt` with the sample file the portal offers, then import once |
| [x] | Authentik image tag in compose | `AUTHENTIK_TAG` defaults to `2026.11.1` (Redis service removed; current Authentik no longer uses it) |
| [x] | Container images and chart on GHCR | Published by the `release` workflow since `v0.1.0`; packages are public (anonymous pull of `0.3.0` works) |
| [x] | Helm chart on a real cluster | Running on a homelab cluster |
| [x] | Full real-device run | [tests/checklist.md](tests/checklist.md) manual section |
| [x] | GitHub release source against real GitHub | Add a public repo, sync, sign the newest asset |

### Known gaps
| Gap | Impact | Proposed fix |
|---|---|---|
| Sources only sync on "Sync now" | New upstream versions are not noticed automatically | Background scheduler with `SOURCE_SYNC_INTERVAL` (default 6h), skipped while a sign job runs |
| No automatic sign or publish of new versions | Admin has to click Sign, then Publish | Per-source `auto_sign` / `auto_publish` flags |
| The zsign per-bundle entitlements patch is carried in this repo | A zsign upgrade can break it; the Dockerfile pins `ZSIGN_COMMIT` and the build fails if the patch no longer applies | Upstream the `ZSIGN_ENTITLEMENTS_DIR` option to zsign |
| App Store bundle-ID conflicts are flagged by hand | Admin sets *App Store conflict* per app; nothing detects it | Optional bundle-ID override at signing (zsign `-b`), with a warning that Google sign-in, keychain sharing etc. may break |
| Install links are issued to any logged-in user, even one with no approved device | Harmless, because iOS refuses the install, but the error is confusing | Only show Install when the user has an approved device, otherwise link to /register |
| Uploaded IPAs have no icon | Letter placeholder in the UI | Extract `CFBundleIcons` PNG from the IPA (decode Apple's CgBI PNG variant) |
| Audit log has no UI | Only visible in the database | Admin → Audit page, CSV export |
| No certificate or profile expiry warning | Installs silently break when the profile expires (12 months) | With ASC automation the expiry dates are known: warn in the UI and notifications. Manual mode: operator-entered dates (Python must not read cert contents) |
| No re-sign "after the profile changed" detection | Operator can forget the Re-sign step | Store the mtime and size of `PROV_PATH` (no content read); show a banner when it changes and no re-sign has run since |
| SQLite and in-process jobs limit you to one backend replica | No HA | Acceptable for under 20 users. Postgres plus an external queue if this ever grows |
| No rate limiting on `/register/udid` and `/auth/*` | Low risk (tokens are single-use, 32 bytes) | Caddy `rate_limit` plugin or ingress annotations |
| The UDID payload's signature is not verified | Someone holding a registration token can submit any UDID, not only their phone's. It still lands as `pending`, and enrollment can no longer change or take over existing devices | Verify the CMS signature against Apple's device CA chain (needs a vetted CA bundle and a CMS library, since `cryptography` cannot verify PKCS#7) |
| `P12_PASSWORD` is passed to zsign as `-p` | Visible to other processes in the backend container via `/proc/*/cmdline` (redacted in job logs) | zsign has no stdin or file option for the password. Keep the backend container single-purpose; patch zsign to read it from an env var or fd if this matters |
| Logout does not end the IdP session | Next login is silent | RP-initiated logout (`end_session_endpoint`) |

### Milestone 2b: App Store Connect automation (opt-in)
- [x] Register / enable / disable devices via the App Store Connect API
- [x] Regenerate the Ad Hoc profile and re-sign automatically after approvals
- [x] Generate an Apple Distribution certificate and `.p12` on demand
- [x] Verify against a real team: key permissions, wildcard bundle id lookup
- [ ] Verify the certificate limit error against a real team (pending validation; does not block 1.0.0)
- [ ] Expiry warnings driven by the certificate and profile expiry dates the API returns
- [ ] Optional revocation of the previous store-generated certificate

### Milestone 2c: existing devices
- [x] Import devices already registered with Apple, from a file or (with automation) from the App Store Connect API
- [x] Link imported devices to accounts by registering the phone or by admin assignment by email (claim applied at login)
- [x] Bulk assignment from a `udid,email` file (devices already in the store; never takes a device from another user)
- [x] Let users rename their own devices (and admins any device). The name comes from enrollment or the import file and is only used in the store; renaming does not change the name in the Apple Developer account
- [x] Show the iOS version (for example `iOS 18.2`) instead of the build number the enrollment payload reports in `VERSION` (for example `22C152`): map the build to its version from a bundled table, and keep the build as a detail for builds the table doesn't know. The table is regenerated weekly from ipsw.me, and deployments can download it on a schedule (`IOS_BUILDS_URL`)

### Milestone 3: Native iOS/iPadOS store app
A companion app the store signs and publishes like any other app. After a user registers a device and installs it once from Safari, the app works as the store on the device, with no need for Safari.

- [ ] SwiftUI app for iPhone and iPad, built from this repo and published as a built-in source/app the store signs for every approved device (same Ad Hoc profile and re-sign flow)
- [ ] Sign-in with OIDC through `ASWebAuthenticationSession`; the session is stored in the Keychain, and new API token auth is needed because session cookies don't fit a native app
- [ ] Browse, search and filter apps by category; app pages with What's new, ratings and reviews
- [ ] Install and update through `itms-services://` install links opened from the app, with the same tokens and manifest as the web store
- [ ] Update badges by comparing installed versions (where iOS allows it) with published versions; otherwise show the "re-signed since you installed" notice from the web store
- [ ] Write reviews and report problems; see your reports and the admin's reply
- [ ] Device status (pending/approved) and a link to registration for new devices
- [ ] Optional push notifications for new versions and replies to reports (needs APNs, which a wildcard Ad Hoc App ID can't grant, so it needs an explicit App ID and profile)
- [ ] Admin views (approve devices, sign and publish) as a later phase

Constraints: Ad Hoc only (hard rule 1). The app is re-signed like every other app when devices are approved. Installs still go through iOS's OTA installer, because an app can't install other apps directly. The API contract (`docs/api-contract.md`) needs a token-based auth section first.

### Milestone 4: enhancements (later)
- User notifications: email or Gotify when *my* device is approved or an app I installed has an update
- Per-app visibility (groups from the OIDC claim)
- Release notes for users on the Apps page (admins already see them; stored since the admin redesign)
- GitHub sources for private repositories (release asset API with a token)
- Backup job (SQLite `.backup` to S3-compatible storage) as an optional compose service and CronJob
- Multi-arch images (amd64 and arm64) for Raspberry Pi and Apple Silicon hosts
- Signed releases: cosign signatures and SBOMs for images and the Helm chart (already published via OCI)
- Optional Postgres backend
- Localization of the UI

## Out of scope
- Enterprise or developer-certificate distribution, or anything that relies on shared certificates
- Browser automation or scraping of the Apple Developer Portal (the App Store Connect API is the only automated path)
- Circumventing App Store DRM or FairPlay encryption (see [docs/ip-responsibility.md](docs/ip-responsibility.md))
- Public or multi-tenant hosting

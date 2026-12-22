# Roadmap

Self-hosted iOS **Ad Hoc** app store for a small private group (fewer than 20 users).

## Principles (non-negotiable)

1. **Ad Hoc distribution only.** No Enterprise certificates, no shared or leaked certificates.
2. **Re-sign every published app whenever a device is approved.** The provisioning profile embeds the device list. An IPA signed with an older profile will not install on a newly added device.
3. **Apple Developer Portal automation is opt-in.** By default device import, profile regeneration and certificate export are done by a human. With `ASC_ENABLED=1` the store does them through the official App Store Connect API (never browser automation), and the manual path keeps working.
4. **Signing material lives outside the repository.** The application only knows the *paths* of the `.p12` and `.mobileprovision` and never reads their contents; the signing tool does. The exceptions are two opt-in modules: App Store Connect, which reads the API key and writes the profile and `.p12` it obtains from Apple, and app sync, which reads the MDM push certificate to reach Apple's push service.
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
- [x] Automatic source sync every `SOURCE_SYNC_HOURS` (default 6, skipped while a job runs), and per-source `auto_sign` / `auto_publish` of the newest new version
- [x] Link a GitHub repository to a manually uploaded app (`SourceIn.app_id`): releases become its new versions, bundle ID checked, unlink keeps every version
- [x] Install only for users with an approved device; app icons read from the IPA; optional bundle ID override at signing
- [x] Audit log page with filters and CSV export; rate limiting on login and enrollment; logout also ends the IdP session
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
| The zsign patches (per-bundle entitlements, password from the environment) are carried in this repo | A zsign upgrade can break them; the Dockerfile pins `ZSIGN_COMMIT` and the build fails if a patch no longer applies | Upstream the `ZSIGN_ENTITLEMENTS_DIR` option (and `ZSIGN_P12_PASSWORD`) to zsign: the PR is prepared in [`backend/zsign/UPSTREAM.md`](backend/zsign/UPSTREAM.md), waiting to be submitted and merged |
| SQLite and in-process jobs limit you to one backend replica | No HA | Acceptable for under 20 users. Postgres plus an external queue if this ever grows |
| The UDID payload's signature is not verified | Someone holding a registration token can submit any UDID, not only their phone's. It still lands as `pending`, and enrollment can no longer change or take over existing devices | Verify the CMS signature against Apple's device CA chain (needs a vetted CA bundle and a CMS library, since `cryptography` cannot verify PKCS#7) |

### Milestone 2b: App Store Connect automation (opt-in)
- [x] Register / enable / disable devices via the App Store Connect API
- [x] Regenerate the Ad Hoc profile and re-sign automatically after approvals
- [x] Generate an Apple Distribution certificate and `.p12` on demand
- [x] Verify against a real team: key permissions, wildcard bundle id lookup
- [ ] Verify the certificate limit error against a real team (pending validation; does not block 1.0.0)
- [x] Expiry warnings driven by the certificate and profile expiry dates the API returns (manual mode: dates entered by the operator)
- [ ] Optional revocation of the previous store-generated certificate

### Milestone 2c: existing devices
- [x] Import devices already registered with Apple, from a file or (with automation) from the App Store Connect API
- [x] Link imported devices to accounts by registering the phone or by admin assignment by email (claim applied at login)
- [x] Bulk assignment from a `udid,email` file (devices already in the store; never takes a device from another user)
- [x] Let users rename their own devices (and admins any device). The name comes from enrollment or the import file and is only used in the store; renaming does not change the name in the Apple Developer account
- [x] Show the iOS version (for example `iOS 18.2`) instead of the build number the enrollment payload reports in `VERSION` (for example `22C152`): map the build to its version from a bundled table, and keep the build as a detail for builds the table doesn't know. The table is regenerated weekly from ipsw.me, and deployments can download it on a schedule (`IOS_BUILDS_URL`)

### Milestone 3: Native iOS/iPadOS store app
A companion app the store signs and publishes like any other app. After a user registers a device and installs it once from Safari, the app works as the store on the device, with no need for Safari. Code in [`ios/`](ios/README.md), operator guide in [docs/install/10-ios-app.md](docs/install/10-ios-app.md).

- [x] SwiftUI app for iPhone and iPad (iOS 17+, Liquid Glass on 26), built from this repo and attached unsigned to every release; stores add the repository as a GitHub source and sign it for every approved device (same Ad Hoc profile and re-sign flow)
- [x] Sign-in with OIDC through the system sign-in sheet; the session is stored in the Keychain, with PKCE and bearer tokens in the API ([App sign-in](docs/api-contract.md#app-sign-in-iphone-and-ipad-app))
- [x] Browse, search and filter apps by category; app pages with What's new, ratings and reviews
- [x] Install and update through `itms-services://` install links opened from the app, with the same tokens and manifest as the web store
- [x] Install and update state per registered device. iOS doesn't let an app see other installed apps, so the store records what it delivers to each device (from Safari or the app) and users can correct it; a re-signed app shows the web store's "delete it first" notice
- [x] Write reviews and report problems; see your reports and the admin's reply
- [x] Device status (pending/approved) and a link to registration for new devices
- [x] Several accounts at once (for example personal and admin), switched under Account
- [x] Admin views: devices, library (sign, publish, upload, settings), sources, reports, signing, jobs, people and audit log. Bulk device import and certificate generation stay on the web
- [x] Verified on a real device: signed by a real store, installing apps from it, install tracking from Safari and the app
- [ ] Verify on a real device: the app updating itself
- [ ] App sync (opt-in, `MDM_ENABLED`): a management profile that only lets the store read the versions of its own apps on a device; implemented and tested with a simulated device, to be verified on a real one
- [ ] Optional push notifications for new versions and replies to reports (needs APNs, which a wildcard Ad Hoc App ID can't grant, so it needs an explicit App ID and profile)
- [ ] List and end the app sign-ins of an account (a lost phone), from the web

Constraints: Ad Hoc only (hard rule 1). The app is re-signed like every other app when devices are approved. Installs still go through iOS's OTA installer, because an app can't install other apps directly.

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

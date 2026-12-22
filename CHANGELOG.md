# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html) as defined in
[CONTRIBUTING.md › Versioning](CONTRIBUTING.md#versioning).

Every pull request that changes behaviour adds a line under **[Unreleased]**. Mark breaking changes with
**Breaking** and say what operators must do. `scripts/version.py next` reads this section to suggest the next version.

## [Unreleased]

## [0.6.0-rc.1] - 2026-12-22

### Added
- App sign-ins: **My devices** lists where the iPhone and iPad app is signed in to your account and ends the sign-in of a
  lost phone. Admins do the same for anyone under **People**. Sign-ins made with the 0.6 app name the device model.
- Verified enrollment: the store checks that a registering iPhone or iPad signed its answer with the certificate Apple built
  into it. Admins see *Not verified* on a device that did not, and in the notification about it. Set
  `ENROLL_REQUIRE_SIGNATURE=1` (Helm `config.enrollRequireSignature`) to refuse such devices; first check that your own
  devices enroll as verified. Devices already in the store carry no mark.
- Push certificate warnings: with app sync on, the store warns 30, 7 and 1 days before the MDM push certificate expires. Enter
  its date once under **Admin → Devices → Certificate and profile expiry**.

## [0.5.0] - 2026-12-22

### Upgrading
From 0.4.0. Back up first; new database tables and columns are added on start-up. There are no breaking changes.
1. Upgrade the store before you publish the new iPhone and iPad app: the app needs a store of its own version or newer.
   Install links made before the upgrade stop working; they last an hour at most.
2. Optional: publish the [iPhone and iPad app](docs/install/10-ios-app.md). Add `nikpcenicni/ipa-store` as a GitHub
   source, or upload `IPA-Store-0.5.0.ipa`.
3. The store starts to record what each device has with this version. People mark the apps they already have once per
   device, in the app under **Updates → Mark Installed Apps**.
4. Optional: set up [app sync](docs/install/11-app-sync.md), which reads it from the devices instead. It needs an MDM push
   certificate from Apple and stays off until you turn it on.
5. Uploaded apps that a source also feeds are now listed under that source, with the uploaded versions marked. If the source
   signs and publishes automatically, that now covers those apps as well.

### Added
- iPhone and iPad app: a native app (SwiftUI, iOS and iPadOS 17 or later, Liquid Glass on 26) that works as the store on
  the device. Browse, search, install and update apps, write reviews, report problems and see your devices. Admins also
  approve and assign devices, sign, publish and upload apps, manage sources, reports and signing, and read jobs and the
  audit log. It holds several accounts, such as a personal and an admin one. Each release attaches it unsigned
  (`IPA-Store-X.Y.Z.ipa`), and your store signs it like any other app. See
  [docs/install/10-ios-app.md](docs/install/10-ios-app.md).
- App sign-in: the app signs in through the same OIDC login (no change at the identity provider) and gets its own token.
  A sign-in lasts `APP_TOKEN_MAX_AGE` (30 days; Helm `config.appTokenMaxAge`), and its admin access `SESSION_MAX_AGE`
  (12 hours), like a web login.
- Installed apps per device: the store records which version it delivered to each registered device, from Safari or the
  app. The apps page can show only what this device has (updates first) or doesn't have, and says *Installed* or *Update*
  instead of always *Get*.
- Device detection: the web store finds out which of your devices it is opened on, by the screen, from registering the
  device, from the app's **Open in Safari**, or from an install. It asks only when two devices can't be told apart.
- App sync (opt-in): users can install a management profile that lets the store and its admins read which versions of the
  store's own apps are on their device, also after an app was deleted. Its only permission is reading installed apps, and
  the store asks iOS only about the apps it publishes. Needs an MDM push certificate from Apple; see
  [docs/install/11-app-sync.md](docs/install/11-app-sync.md). Off unless `MDM_ENABLED=1` (Helm `config.mdm.enabled`).
- Install overview: every app shows admins on how many devices it is, and lists the devices with app sync that have it, with
  their version.
- Unpublish: take back a version, live or old, from the version history on the web and in the app. Its install links stop
  working and its signed file is deleted. It can be signed and published again, which is also how to go back to an older
  version.

### Changed
- An app you uploaded by hand moves to its source once a source feeds it: it is listed there only, the source's automatic
  signing and publishing applies to its new versions, and the versions you uploaded are marked **Uploaded**. A release that
  is the same as an uploaded version takes that version over instead of failing with *same IPA as version …*; old entries
  like that are cleaned up at the next sync.

### Fixed
- A new GitHub release with the same version number as a build already in the store (a final release after its release
  candidates, for example) was taken for the older one, so it was neither offered for signing nor signed automatically.

## [0.5.0-rc.5] - 2026-12-22

### Changed
- An app you uploaded by hand moves to its source once a source feeds it: it is listed there only, the source's automatic
  signing and publishing applies to its new versions, and the versions you uploaded are marked **Uploaded**. A release that
  is the same as an uploaded version takes that version over instead of failing with *same IPA as version …*; old entries
  like that are cleaned up at the next sync.

### Fixed
- A new GitHub release with the same version number as a build already in the store (a final release after its release
  candidates, for example) was taken for the older one, so it was neither offered for signing nor signed automatically.

### Added
- Installed filter: the apps page, on the web and in the iPhone and iPad app, can show only the apps this device has
  (updates first) or doesn't have. Web app cards say *Installed* or *Update* instead of always *Get*.
- Admin: unpublish a version, live or old, from the version history on the web and in the app. Its install links stop
  working and its signed file is deleted. It can be signed and published again, which is also how to go back to an older
  version.
- Admin: every app shows on how many devices it is, and lists the devices with app sync that have it, with their version.
  The app sync profile and page now say that admins can see this.

## [0.5.0-rc.4] - 2026-12-22

### Added
- App sync (opt-in): users can install a management profile that lets the store read which versions of its own apps are
  on their device, so Install and Update are always right, also after deleting an app. Its only permission is reading
  installed apps, and the store asks iOS only about the apps it publishes. Needs an MDM push certificate from Apple; see
  [docs/install/11-app-sync.md](docs/install/11-app-sync.md). Off unless `MDM_ENABLED=1` (Helm `config.mdm.enabled`).

## [0.5.0-rc.3] - 2026-12-21

### Added
- iPhone and iPad app: several accounts, such as a personal and an admin one. Add them and switch between them
  under **Account**. The account you are signed in to now is kept.
- Web store: finds out which of your devices it is opened on, by the screen, from registering the device, from the app's
  **Open in Safari**, or from an install, and shows it on the install page and under *My devices*. It asks only when two
  devices can't be told apart.

## [0.5.0-rc.2] - 2026-12-21

### Added
- Installed apps per device: the store records which version it delivered to each registered device, from Safari or the
  app, and the iPhone and iPad app uses that to show Install, Update or Reinstall. Apps installed before this can be marked
  once per device under **Updates → Mark Installed Apps**. With two devices of the same model, the app and the web install
  page ask which one you are using.

### Fixed
- The iPhone and iPad app didn't know about apps installed from Safari, and counted an install cancelled in the iOS prompt.

## [0.5.0-rc.1] - 2026-12-21

### Added
- iPhone and iPad app: a native app (SwiftUI, iOS and iPadOS 17 or later, Liquid Glass on 26) that works as the store on
  the device. Browse, search, install and update apps, write reviews, report problems and see your devices. Admins also
  approve and assign devices, sign, publish and upload apps, manage sources, reports and signing, and read jobs and the
  audit log. Each release attaches it unsigned (`IPA-Store-X.Y.Z.ipa`): add `nikpcenicni/ipa-store` as a GitHub source, or
  upload the file, and your store signs it like any other app. See [docs/install/10-ios-app.md](docs/install/10-ios-app.md).
- App sign-in: the app signs in through the same OIDC login (no change at the identity provider) and gets its own token.
  A sign-in lasts `APP_TOKEN_MAX_AGE` (30 days; Helm `config.appTokenMaxAge`), and its admin access `SESSION_MAX_AGE`
  (12 hours), like a web login.

## [0.4.0] - 2026-12-21

### Upgrading
From 0.3.0. Back up first; new database tables and columns are added on start-up.
1. Check the three **Breaking** entries under *Changed*. With OIDC, register `https://<store-domain>/` as a post-logout
   redirect URI at the IdP before upgrading, or set `OIDC_RP_LOGOUT=0`. The other two only concern your own zsign build
   (`ZSIGN_BIN`) and the Compose `authentik` profile.
2. Sources now sync by themselves every 6 hours. Set `SOURCE_SYNC_HOURS=0` (Helm `config.sourceSyncHours: 0`) to keep
   syncing by hand. Nothing is signed or published automatically unless you turn it on for a source.
3. Login and enrollment are limited to 30 requests a minute per client IP. Behind a tunnel or CDN all users share one
   address: raise `RATE_LIMIT_PER_MINUTE` if logins fail with 429. On Kubernetes, enable `networkPolicy`.
4. After upgrading, click **Re-sign all apps** (Admin → Sources). It fills in icons for apps that had none and records
   which profile each app was signed with, so the store can tell when the profile changes.
5. Without App Store Connect automation, enter the expiry dates under **Admin → Devices → Certificate and profile
   expiry** to get the warnings.

From an older version, follow the *Upgrading* steps of each release in between first.

### Added
- Link a GitHub repository to an uploaded app: Admin → Sources → the app → **Link GitHub repo** adds a GitHub source bound to an existing app (`app_id` in `POST /api/admin/sources`), so the repository's releases become new versions of it. A release whose IPA has another bundle ID, or that repeats a version already there, is marked failed when signed and never changes the app; deleting the source unlinks it and keeps every version.
- A website on GitHub Pages (https://pcenicni.dev/ipa-store/): a home page, and the docs rendered from the repo's Markdown with search, built and published by the `pages` workflow (`website/`).
- Assign device owners in bulk: Admin → Devices → Import existing devices → **Assign owners** takes a `udid,email` file (`POST /api/admin/devices/assign-bulk`). Devices of users who have logged in are linked now, the rest when the owner first logs in; devices that already belong to someone are skipped.
- Rename devices: users rename their own on **My devices** (`PATCH /api/devices/{id}`), admins any device (`PATCH /api/admin/devices/{id}`). Store only; the Apple Developer account keeps its name.
- iOS versions on devices: `iOS 18.2` instead of the build they reported (`22C152`). Devices gain an `ios_version` field. The build table ships with the store (`scripts/update-ios-builds.py`, data from ipsw.me) and a weekly workflow keeps it current; set `IOS_BUILDS_URL` to download it on a schedule (`IOS_BUILDS_SYNC_HOURS`, off by default).
- End-to-end browser tests for contributors: `e2e/` (Playwright with Chromium) runs on every pull request against the real backend and the built frontend: login and the admin boundary, approving a device, publishing and installing an app, and phone-width layout. See [Local development › End-to-end tests](docs/install/09-local-development.md#end-to-end-tests).
- Audit log page: Admin → Audit lists every recorded action, newest first, filtered by action, actor email, text and date range, with **Load more** and **Download CSV** (`GET /api/admin/audit`, `GET /api/admin/audit.csv`; spreadsheet formulas in cells are neutralised).
- Rate limiting for login and enrollment: `/auth/*`, `/register/profile` and `/register/udid` are limited in the backend, so Compose and Kubernetes get it alike: `RATE_LIMIT_PER_MINUTE` requests per client IP per minute (default 30, Helm `config.rateLimitPerMinute`, `0` off), then `429` with `Retry-After`. New metric `ipa_store_rate_limited_total{route}`.
- App icons read from the IPA: apps without an `iconURL` (uploaded IPAs, GitHub sources) show the icon from the IPA, converted from Apple's CgBI PNG format, when the IPA is uploaded or signed. Existing apps get theirs at the next sign or **Re-sign all apps**.
- Automatic source sync: every `SOURCE_SYNC_HOURS` (default 6; `0` turns it off; Helm `config.sourceSyncHours`). A round is skipped while a job is queued or running. Sources gain `last_auto_sync_at` and `next_auto_sync_at`.
- Automatic signing and publishing per source: **Sign new versions automatically** and **Publish them once signed** (`auto_sign`, `auto_publish`, off by default): after a sync, the newest new version of each app is signed and, with `auto_publish`, published like **Publish** does. Set them in Add source or on the source page (`PATCH /api/admin/sources/{id}`, also renames). Each step is notified. Jobs gain `auto`, and the sync response gains `auto_sign_jobs`.
- Certificate and profile expiry warnings: admin pages show a banner from `EXPIRY_WARN_DAYS` (30) days before either date, and notifications are sent at 30, 7 and 1 days and on expiry (once each, also across restarts). With App Store Connect automation the dates come from Apple; otherwise enter them under **Admin → Devices → Certificate and profile expiry** (`GET /api/admin/signing/status`, `PUT /api/admin/signing/expiry`).
- A reminder to re-sign after replacing the profile: admin pages show *The provisioning profile changed since the last re-sign* with a **Re-sign all apps** button after the profile file is replaced (compared by modification time and size; the file is never read). Apps published before this version are compared from their next sign or re-sign on.
- Bundle ID override: Admin → Sources → an app → **Bundle ID override** signs the app under another bundle ID (zsign `-b`, `signing_bundle_id` in `PATCH /api/admin/apps/{id}`), so a build that keeps an App Store app's ID can install next to it. App extensions are renamed with it, and their entitlements and the install manifest use the new IDs. It applies on the next sign; the app page shows when a signed version still carries the old ID and offers **Re-sign now**. The page warns that Google sign-in, keychain sharing, push, App Groups and associated domains may break.

### Changed
- **Breaking** (operators using OIDC): **Log out** now also ends the IdP session (RP-initiated logout), and `POST /auth/logout` answers `200 {"redirect": url|null}` instead of `204`. Register `https://<store-domain>/` as a post-logout redirect URI at the IdP (Keycloak: *Valid post logout redirect URIs*; Authentik: a second redirect URI), or set `OIDC_RP_LOGOUT=0` (Helm `config.oidc.rpLogout: false`) to keep the old behaviour. Without it, Keycloak shows *Invalid redirect uri* after logout.
- **Breaking** (only if `ZSIGN_BIN` points at your own zsign build): `P12_PASSWORD` is passed to zsign in its environment (`ZSIGN_P12_PASSWORD`) instead of as `-p`, so other processes can no longer read it from the command line. The backend image's zsign carries a second patch for this (`backend/zsign/p12-password-env.patch`); a stock zsign cannot open a password-protected `.p12` any more. If you use your own zsign, build it with both patches in `backend/zsign/`.
- **Breaking** (Compose `authentik` profile only): Authentik defaults to `2026.11.1` (was `2025.2.4`). Authentik no longer uses Redis, so the `authentik-redis` service and its volume are gone, and Authentik's files now live in the `authentik_data` volume mounted at `/data` (was `authentik_media` at `/media`). If you run this profile: back up the `authentik_db` volume, read Authentik's release notes between your version and 2026.11, and move any custom media into the new volume. Or pin `AUTHENTIK_TAG` to your current version until you are ready.
- Audit entries for added sources record the URL without user info or query string.
- Users without an approved device see **Register this device** (or *waiting for approval*) instead of **Install**, and `POST /api/apps/{id}/install-link` answers `409 {"detail": "no approved device"}` for them, admins included.

### Fixed
- Local development: the Vite dev and preview proxy now forwards the enrollment callback (`/register/udid?token=…`) to the backend. Caddy and Kubernetes were not affected.

## [0.3.0] - 2026-12-21

### Upgrading
From 0.2.0: nothing to do. New tables (`reviews`, `issue_reports`) and columns are created on start-up. From 0.1.0
or a 0.2.0 release candidate, follow the 0.2.0 *Upgrading* steps in
[CHANGELOG.md](https://github.com/nikpcenicni/ipa-store/blob/v0.3.0/CHANGELOG.md) first (**Re-sign all apps** is now under
**Sources**).

### Added
- Ratings and reviews: users rate apps 1–5 stars with an optional review on the app's page; the Apps list shows the average. Admins can remove reviews (audited). `GET /api/apps/{id}/reviews`, `PUT`/`DELETE /api/apps/{id}/review`, `DELETE /api/admin/reviews/{id}`.
- Issue reports: **Report a problem** on an app's page (won't install, crashes, a feature is broken, outdated, other). Admins are notified and handle them under **Admin → Reports**; a note on resolving is shown to the reporter. `POST /api/apps/{id}/reports`, `GET /api/reports/mine`, `GET /api/admin/reports`, `POST /api/admin/reports/{id}/resolve|reopen`.
- App categories (AltStore's set: Games, Entertainment, Photo & Video, Social, Utilities, Lifestyle, Developer, Other). Taken from an AltStore source's `category`; admins can set or override it on the app's page (`PATCH /api/admin/apps/{id}` `category`).
- A logo, used in the header and as the favicon and home-screen icon (`favicon.svg`, `favicon-32.png`, `apple-touch-icon.png`).

### Changed
- The Apps page is a grid of app cards grouped by category, with category filters, sorting (name, top rated, recently updated), ratings and a *New* tag for builds signed in the last 14 days. The search box is a normal height again (it was 240px tall).
- **Re-sign all apps** moved from Devices to Sources.
- On start-up the backend creates the new `reviews` and `issue_reports` tables and adds `apps.category` and `apps.source_category`; no manual migration is needed.
- Phones: admins get a menu button instead of the row of nav links; nothing on any page scrolls sideways any more (device filters wrap, job logs wrap long paths, and text fields are 16px so iOS doesn't zoom in on them).

## [0.2.0] - 2026-12-21

### Upgrading
From 0.1.0 (the 0.2.0 release candidates are listed below for reference). Before or right after upgrading:
1. Set `SIGNING_TEAM_ID` (Helm `config.signingTeamId`) to your 10-character Apple team ID. Without it, apps signed with
   a wildcard profile still install but do not launch.
2. Check the four **Breaking** entries under *Security*: `SMTP_TLS`, https-only sources, `email_verified`, and
   `POST /auth/logout`.
3. After upgrading, click **Re-sign all apps**, then ask users to delete and reinstall their apps (apps with
   extensions in particular: they are now signed with their own identity).
4. To use GitHub release sources, add `api.github.com,github.com,objects.githubusercontent.com,release-assets.githubusercontent.com`
   to `SOURCE_ALLOWED_HOSTS`, and optionally set `GITHUB_TOKEN`.
5. Keep the backend image's zsign (`ZSIGN_BIN` default): it carries the per-extension entitlements patch.
6. Everyone is logged out once, and install links issued before the upgrade stop working. New database columns are
   added on start-up; no manual migration is needed.

### Security
- **Breaking**: email notifications require TLS. STARTTLS failures used to be ignored and the SMTP password was then
  sent in plain text, and the server certificate was not verified. New `SMTP_TLS` (`starttls` default, `ssl`, `none`).
  Operator action: for a plain relay without credentials set `SMTP_TLS=none`; for port 465 set `SMTP_TLS=ssl`.
- **Breaking**: sources and IPA downloads must use `https://`, including every redirect hop, so an IPA cannot be
  swapped in transit before it is signed with your certificate. Operator action: switch `http://` sources to https;
  `SOURCE_ALLOW_HTTP=1` restores the old behaviour for local development only.
- **Breaking**: the email from the IdP is stored only when `email_verified` is true, because emails link devices to
  accounts (assignment by email and claims) and an unverified one could be set to someone else's address. Operator
  action: check that your IdP sends `email_verified: true` (see the OIDC install guides), or set
  `OIDC_REQUIRE_EMAIL_VERIFIED=0` if users cannot change their own email.
- **Breaking**: logging out is `POST /auth/logout` with the `X-Requested-With: ipa-store` header (204) instead of
  `GET`, so another site cannot log users out with a link. Operator action: update any script that called the GET.
- Device enrollment validates the UDID format and matches it exactly. A crafted UDID such as `%` could previously match
  another user's device and take it over. Enrolling a device owned by another account no longer changes its details.
- Logins now expire `SESSION_MAX_AGE` after sign-in (default 12 hours), however active the user is, so removing admin
  rights or a user in the IdP takes effect within that time. Previously an active session lasted indefinitely, and up
  to 14 days when idle. Existing sessions are logged out once on upgrade.
- The Gotify token is sent in the `X-Gotify-Key` header instead of the URL, so it no longer appears in access logs.
- Install links are signed with a key derived from `SESSION_SECRET` instead of the secret itself. Install links issued
  before the upgrade stop working; users tap **Install** again.
- Caddy checks `/metrics` against the client address (`client_ip`) instead of the peer address, and the docs explain
  that behind another proxy or tunnel you must set `METRICS_TOKEN` or `trusted_proxies`.
- App icons are downloaded during source sync (same host allowlist, https only, 1 MiB, PNG/JPEG/GIF/WebP only) and
  served from `/api/apps/{id}/icon`, so users' browsers no longer contact source hosts. `icon_url` in the API is now
  that path or `null`. Icon hosts must be in `SOURCE_ALLOWED_HOSTS`. Existing apps get their icon at the next sync.
- The SPA is served with a strict Content-Security-Policy (same-origin scripts, styles, images and requests) by both
  Caddy and the frontend image, so Helm installs get it too.


### Added
- Admin redesign: a sidebar layout with **People** (roles, device counts, last sign-in), **Devices** (filters by status and owner, an *Unassigned* section, search) and **Jobs**. The store pages (Apps, Install, My devices) use the same layout.
- Sources work like folders: a source opens to its apps, each app shows all its versions newest first (by version number, so 2.10 is above 2.9), and only the newest version is offered for signing and publishing. Release notes and dates from sources are shown as *What's new*.
- GitHub release sources: add `owner/repo` for apps published as release assets without an AltStore `source.json`. Needs `api.github.com,github.com,objects.githubusercontent.com,release-assets.githubusercontent.com` in `SOURCE_ALLOWED_HOSTS`; optional `GITHUB_TOKEN` (Helm `secrets.githubToken`).
- API: `GET /api/admin/users`, `GET /api/admin/apps`, `GET /api/admin/apps/{id}/icon`, `POST /api/admin/sources/github/preview`; `kind`, `asset_pattern`, `include_prereleases` on sources; `notes` and `released_at` on versions.
- Per-app **App Store conflict** (`replaces_app`, `PATCH /api/admin/apps/{id}`): for builds that keep the official app's bundle ID, the install page tells users to delete the App Store app first (#12).
- The install page shows when a build was signed and, on a phone that installed the same version before a re-sign, says to delete the app before installing again (#11).

### Changed
- On start-up the backend adds new nullable columns to existing tables (`sources`, `app_versions`, `apps`, `registration_tokens`); no manual migration is needed.
- `/admin/sources` and `/admin/devices` moved into the new layout; the old flat versions list is replaced by the per-app view.

### Fixed
- App extensions are signed with their own `application-identifier` (`TEAM.<extension bundle id>`) instead of the main app's. The backend image now builds a pinned zsign with a small patch (`backend/zsign/`); with another `ZSIGN_BIN` the job log warns. **Re-sign all apps** after upgrading, then delete and reinstall apps that have extensions (#8).
- Tapping **Install** twice on the registration profile no longer ends in "MDM server returned status code 400": a repeat from the same device gets the first result (#9).
- Apple sync with no `.p12` in the store says to generate a distribution certificate instead of suggesting `ASC_CERTIFICATE_ID` for a certificate the store cannot sign with; the Apple panel shows it as the next step (#10).
- `HEAD` on `/manifest/*.plist` and `/ipas/*.ipa` (sent by iOS before every OTA download) returns the headers instead of 405 (#13).
- Apps signed with a wildcard Ad Hoc profile installed but did not launch: zsign copied the profile's entitlements
  (`application-identifier` = `TEAMID.*`, iOS 26 `hardened-process` keys) into the app. With the new
  `SIGNING_TEAM_ID` the store builds an entitlements file from the app's own entitlements (own
  `application-identifier`, keychain groups moved to your team, `get-task-allow` false, capabilities a wildcard App ID
  cannot grant removed and listed in the job log) and passes it with `-e`. Operator action: set `SIGNING_TEAM_ID`
  (Helm `config.signingTeamId`), then **Re-sign all apps** and reinstall. App Groups, push and other capabilities
  still do not work with a wildcard profile.

## [0.2.0-rc.2] - 2026-12-21

### Upgrading
Release candidate: test on staging first. No breaking changes since rc.1; the database gets new nullable columns on start-up.
1. Click **Re-sign all apps**, then delete and reinstall apps that have extensions (widgets, share, Safari): they are now signed with their own identity.
2. Using GitHub release sources: add `api.github.com,github.com,objects.githubusercontent.com,release-assets.githubusercontent.com` to `SOURCE_ALLOWED_HOSTS`, and optionally set `GITHUB_TOKEN`.
3. If you set `ZSIGN_BIN` to your own zsign, switch back to the image's patched one, or extensions keep the main app's identity (the job log warns).

### Added
- Admin redesign: a sidebar layout with **People** (roles, device counts, last sign-in), **Devices** (filters by status and owner, an *Unassigned* section, search) and **Jobs**. The store pages (Apps, Install, My devices) use the same layout.
- Sources work like folders: a source opens to its apps, each app shows all its versions newest first (by version number, so 2.10 is above 2.9), and only the newest version is offered for signing and publishing. Release notes and dates from sources are shown as *What's new*.
- GitHub release sources: add `owner/repo` for apps published as release assets without an AltStore `source.json`. Needs `api.github.com,github.com,objects.githubusercontent.com,release-assets.githubusercontent.com` in `SOURCE_ALLOWED_HOSTS`; optional `GITHUB_TOKEN` (Helm `secrets.githubToken`).
- API: `GET /api/admin/users`, `GET /api/admin/apps`, `GET /api/admin/apps/{id}/icon`, `POST /api/admin/sources/github/preview`; `kind`, `asset_pattern`, `include_prereleases` on sources; `notes` and `released_at` on versions.

- Per-app **App Store conflict** (`replaces_app`, `PATCH /api/admin/apps/{id}`): for builds that keep the official app's bundle ID, the install page tells users to delete the App Store app first (#12).
- The install page shows when a build was signed and, on a phone that installed the same version before a re-sign, says to delete the app before installing again (#11).

### Fixed
- App extensions are signed with their own `application-identifier` (`TEAM.<extension bundle id>`) instead of the main app's. The backend image now builds a pinned zsign with a small patch (`backend/zsign/`); with another `ZSIGN_BIN` the job log warns. **Re-sign all apps** after upgrading, then delete and reinstall apps that have extensions (#8).
- Tapping **Install** twice on the registration profile no longer ends in "MDM server returned status code 400": a repeat from the same device gets the first result (#9).
- Apple sync with no `.p12` in the store says to generate a distribution certificate instead of suggesting `ASC_CERTIFICATE_ID` for a certificate the store cannot sign with; the Apple panel shows it as the next step (#10).
- `HEAD` on `/manifest/*.plist` and `/ipas/*.ipa` (sent by iOS before every OTA download) returns the headers instead of 405 (#13).

### Changed
- On start-up the backend adds new nullable columns to existing tables (`sources`, `app_versions`, `apps`, `registration_tokens`); no manual migration is needed.
- `/admin/sources` and `/admin/devices` moved into the new layout; the old flat versions list is replaced by the per-app view.

## [0.2.0-rc.1] - 2026-12-21

### Upgrading
Release candidate: test on staging before relying on it. Before or right after upgrading:
1. Set `SIGNING_TEAM_ID` (Helm `config.signingTeamId`) to your 10-character Apple team ID, then **Re-sign all apps**
   and reinstall them. Without it, apps signed with a wildcard profile still install but do not launch.
2. Check the four **Breaking** entries below: `SMTP_TLS`, https-only sources, `email_verified`, and `POST /auth/logout`.
3. Everyone is logged out once, and install links issued before the upgrade stop working.

### Security
- **Breaking**: email notifications require TLS. STARTTLS failures used to be ignored and the SMTP password was then
  sent in plain text, and the server certificate was not verified. New `SMTP_TLS` (`starttls` default, `ssl`, `none`).
  Operator action: for a plain relay without credentials set `SMTP_TLS=none`; for port 465 set `SMTP_TLS=ssl`.
- **Breaking**: sources and IPA downloads must use `https://`, including every redirect hop, so an IPA cannot be
  swapped in transit before it is signed with your certificate. Operator action: switch `http://` sources to https;
  `SOURCE_ALLOW_HTTP=1` restores the old behaviour for local development only.
- **Breaking**: the email from the IdP is stored only when `email_verified` is true, because emails link devices to
  accounts (assignment by email and claims) and an unverified one could be set to someone else's address. Operator
  action: check that your IdP sends `email_verified: true` (see the OIDC install guides), or set
  `OIDC_REQUIRE_EMAIL_VERIFIED=0` if users cannot change their own email.
- **Breaking**: logging out is `POST /auth/logout` with the `X-Requested-With: ipa-store` header (204) instead of
  `GET`, so another site cannot log users out with a link. Operator action: update any script that called the GET.
- Device enrollment validates the UDID format and matches it exactly. A crafted UDID such as `%` could previously match
  another user's device and take it over. Enrolling a device owned by another account no longer changes its details.
- Logins now expire `SESSION_MAX_AGE` after sign-in (default 12 hours), however active the user is, so removing admin
  rights or a user in the IdP takes effect within that time. Previously an active session lasted indefinitely, and up
  to 14 days when idle. Existing sessions are logged out once on upgrade.
- The Gotify token is sent in the `X-Gotify-Key` header instead of the URL, so it no longer appears in access logs.
- Install links are signed with a key derived from `SESSION_SECRET` instead of the secret itself. Install links issued
  before the upgrade stop working; users tap **Install** again.
- Caddy checks `/metrics` against the client address (`client_ip`) instead of the peer address, and the docs explain
  that behind another proxy or tunnel you must set `METRICS_TOKEN` or `trusted_proxies`.
- App icons are downloaded during source sync (same host allowlist, https only, 1 MiB, PNG/JPEG/GIF/WebP only) and
  served from `/api/apps/{id}/icon`, so users' browsers no longer contact source hosts. `icon_url` in the API is now
  that path or `null`. Icon hosts must be in `SOURCE_ALLOWED_HOSTS`. Existing apps get their icon at the next sync.
- The SPA is served with a strict Content-Security-Policy (same-origin scripts, styles, images and requests) by both
  Caddy and the frontend image, so Helm installs get it too.

### Fixed
- Apps signed with a wildcard Ad Hoc profile installed but did not launch: zsign copied the profile's entitlements
  (`application-identifier` = `TEAMID.*`, iOS 26 `hardened-process` keys) into the app. With the new
  `SIGNING_TEAM_ID` the store builds an entitlements file from the app's own entitlements (own
  `application-identifier`, keychain groups moved to your team, `get-task-allow` false, capabilities a wildcard App ID
  cannot grant removed and listed in the job log) and passes it with `-e`. Operator action: set `SIGNING_TEAM_ID`
  (Helm `config.signingTeamId`), then **Re-sign all apps** and reinstall. App Groups, push and other capabilities
  still do not work with a wildcard profile, and app extensions get the main app's entitlements.

## [0.1.0] - 2026-12-21

First tagged release. Installs built from `main` before this release can switch to it without data changes: check out
`v0.1.0`, set `IPA_STORE_VERSION=0.1.0` (Compose) or install the chart at `--version 0.1.0` (Helm), and keep the existing
volumes.

### Added
- Self-hosted Ad Hoc store: OIDC login, device enrollment through a one-time `.mobileconfig`, admin approval with the
  100-device quota (warning at 80), zsign signing, automatic re-sign of all apps on approval, and `itms-services` installs
  with signed, expiring links.
- App sources: manual IPA upload and AltStore-format sources limited to `SOURCE_ALLOWED_HOSTS`.
- Optional App Store Connect automation (`ASC_ENABLED`): registers devices, regenerates the Ad Hoc profile and generates a
  distribution certificate through the official API.
- Import of devices already registered with Apple (from a file or the App Store Connect API) and linking them to accounts
  by enrolling the phone or by assignment by email.
- Docker Compose with Caddy, a Helm chart, Prometheus metrics, Gotify and email notifications.
- Versioning: a single `VERSION`, `scripts/version.py`, this changelog, and a release workflow that publishes versioned
  images, the Helm chart (OCI) and a GitHub release for every `vX.Y.Z` tag.
- `/healthz` reports the running version, and `/metrics` exports `ipa_store_build_info{version}`.

[Unreleased]: https://github.com/nikpcenicni/ipa-store/compare/v0.6.0-rc.1...HEAD
[0.6.0-rc.1]: https://github.com/nikpcenicni/ipa-store/compare/v0.5.0...v0.6.0-rc.1
[0.5.0]: https://github.com/nikpcenicni/ipa-store/compare/v0.5.0-rc.5...v0.5.0
[0.5.0-rc.5]: https://github.com/nikpcenicni/ipa-store/compare/v0.5.0-rc.4...v0.5.0-rc.5
[0.5.0-rc.4]: https://github.com/nikpcenicni/ipa-store/compare/v0.5.0-rc.3...v0.5.0-rc.4
[0.5.0-rc.3]: https://github.com/nikpcenicni/ipa-store/compare/v0.5.0-rc.2...v0.5.0-rc.3
[0.5.0-rc.2]: https://github.com/nikpcenicni/ipa-store/compare/v0.5.0-rc.1...v0.5.0-rc.2
[0.5.0-rc.1]: https://github.com/nikpcenicni/ipa-store/compare/v0.4.0...v0.5.0-rc.1
[0.4.0]: https://github.com/nikpcenicni/ipa-store/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/nikpcenicni/ipa-store/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/nikpcenicni/ipa-store/compare/v0.1.0...v0.2.0
[0.2.0-rc.2]: https://github.com/nikpcenicni/ipa-store/compare/v0.2.0-rc.1...v0.2.0-rc.2
[0.2.0-rc.1]: https://github.com/nikpcenicni/ipa-store/compare/v0.1.0...v0.2.0-rc.1
[0.1.0]: https://github.com/nikpcenicni/ipa-store/releases/tag/v0.1.0

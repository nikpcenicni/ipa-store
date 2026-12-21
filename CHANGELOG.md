# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html) as defined in
[CONTRIBUTING.md › Versioning](CONTRIBUTING.md#versioning).

Every pull request that changes behaviour adds a line under **[Unreleased]**. Mark breaking changes with
**Breaking** and say what operators must do. `scripts/version.py next` reads this section to suggest the next version.

## [Unreleased]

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

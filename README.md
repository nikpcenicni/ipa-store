# ipa-store

Self-hosted iOS **Ad Hoc** app store for a small private group (<20 users):
FastAPI + SQLite + OIDC (Authlib) + zsign, React SPA, Caddy with Let's Encrypt.

- Users log in via OIDC, install a one-time **mobileconfig** that reports the device UDID, and wait for approval.
- Admins approve devices (hard limit 100, warning at 80; disabled devices still count), export the Apple batch-import file,
  regenerate the Ad Hoc profile **by hand** in the Apple Developer Portal, then **re-sign all apps** (also triggered automatically on approval).
  Or let the store do the Apple steps through the official App Store Connect API (opt-in).
- Apps come from manual IPA upload, AltStore-format sources or GitHub releases (allowlisted hosts only), are signed with zsign, and install via `itms-services://`.
  Sources sync on a schedule, and each one can sign and publish new versions by itself.
- An optional native app for iPhone and iPad ([guide](docs/install/10-ios-app.md)) does the same, admin pages included. The store signs it like any other app.
- Knows what is installed on each registered device, from its own deliveries or, with the optional [app sync](docs/install/11-app-sync.md) profile, from the device itself.
- Admins get an audit log with CSV export, and warnings before the certificate or profile expires.

**Website and docs: https://pcenicni.dev/ipa-store/**

## Screenshots
| Apps (iPhone) | Install (iPhone) | Register (iPhone) |
|---|---|---|
| <img src="docs/screenshots/1-apps-iphone.png" width="240"> | <img src="docs/screenshots/2-install-iphone.png" width="240"> | <img src="docs/screenshots/3-register-iphone.png" width="240"> |

The native app, with its admin pages on iPhone and iPad:

| Apps | An app | Where an app is installed (admin) | The same on iPad |
|---|---|---|---|
| <img src="docs/screenshots/10-app-apps-iphone.png" width="180"> | <img src="docs/screenshots/11-app-detail-iphone.png" width="180"> | <img src="docs/screenshots/12-app-admin-iphone.png" width="180"> | <img src="docs/screenshots/13-app-admin-ipad.png" width="300"> |

Admin on the web: [devices](docs/screenshots/4-admin-devices.png) · [sources](docs/screenshots/5-admin-sources.png) · [a source and its automation](docs/screenshots/8-admin-source.png) · [an app and its settings](docs/screenshots/7-admin-app.png) · [audit log](docs/screenshots/9-admin-audit.png)

Apps in [dark mode](docs/screenshots/6-apps-iphone-dark.png). The people, devices and apps shown are made up.

| Doc | |
|---|---|
| [docs/install/](docs/install/README.md) | **Installation guides**: prerequisites, Apple signing, Authentik/Keycloak, Docker Compose, Kubernetes, first run, operations, troubleshooting, local development |
| [ROADMAP.md](ROADMAP.md) | Principles, status, known gaps, planned enhancements |
| [CONTRIBUTING.md](CONTRIBUTING.md) | How to contribute, semantic versioning policy, when versions are bumped |
| [CHANGELOG.md](CHANGELOG.md) | Changes per release, with upgrade notes |
| [docs/releasing.md](docs/releasing.md) | Release procedure: version bump, tag, published images and Helm chart |
| [AGENTS.md](AGENTS.md) | Conventions and skills for AI coding agents working on this repo |
| [docs/manual-steps.md](docs/manual-steps.md) | Steps a human must do (OIDC, certs, Apple Portal loop, device test) |
| [docs/apple-portal-steps.md](docs/apple-portal-steps.md) | Exact Apple Developer Portal click-path |
| [docs/https.md](docs/https.md) | Why HTTPS is mandatory, Caddy/LE |
| [docs/ip-responsibility.md](docs/ip-responsibility.md) | Operator's redistribution responsibility |
| [docs/api-contract.md](docs/api-contract.md) | HTTP API contract |
| [tests/checklist.md](tests/checklist.md) | Definition of Done / pre-launch checklist |

Certificates (`.p12`, `.mobileprovision`) never go in this repo; they are mounted read-only at `/certs` and referenced by path only.

## Quick start
```bash
git clone https://github.com/nikpcenicni/ipa-store.git && cd ipa-store
git checkout v0.4.0 && cd docker          # a release tag; see CHANGELOG.md
cp .env.example .env && $EDITOR .env      # set IPA_STORE_VERSION=0.4.0; see docs/install/04-docker-compose.md
docker compose pull backend frontend && docker compose up -d
```
Kubernetes: `helm install ipa-store oci://ghcr.io/nikpcenicni/charts/ipa-store --version 0.4.0 -f my-values.yaml` ([guide](docs/install/05-kubernetes.md)).

## Versions
Releases follow [semantic versioning](CONTRIBUTING.md#versioning) and are tagged `vX.Y.Z`. Each release publishes
`ghcr.io/nikpcenicni/ipa-store-{backend,frontend}:X.Y.Z`, the Helm chart `oci://ghcr.io/nikpcenicni/charts/ipa-store`
at the same version, and release notes from [CHANGELOG.md](CHANGELOG.md). Before 1.0.0, minor releases may contain
breaking changes; they are marked **Breaking** in the notes with upgrade steps.

## Tests
```bash
cd backend && pip install -r requirements-dev.txt && python -m pytest -q   # backend
python3 -m pytest -q tests/                                                 # export validator
cd frontend && npm ci && npm run build && npx vitest run                    # frontend
cd e2e && npm ci && npx playwright test                                     # browser tests; see docs/install/09-local-development.md
BASE_URL=http://localhost:8080 scripts/smoke.sh                             # against a running dev stack (ALLOW_DEV_LOGIN=1)
```

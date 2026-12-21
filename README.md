# ipa-store

Self-hosted iOS **Ad Hoc** app store for a small private group (<20 users):
FastAPI + SQLite + OIDC (Authlib) + zsign, React SPA, Caddy with Let's Encrypt.

- Users log in via OIDC, install a one-time **mobileconfig** that reports the device UDID, and wait for approval.
- Admins approve devices (hard limit 100, warning at 80; disabled devices still count), export the Apple batch-import file,
  regenerate the Ad Hoc profile **by hand** in the Apple Developer Portal, then **re-sign all apps** (also triggered automatically on approval).
- Apps come from manual IPA upload or AltStore-format sources (allowlisted hosts only), are signed with zsign, and install via `itms-services://`.

## Screenshots
| Apps (iPhone) | Install (iPhone) | Register (iPhone) |
|---|---|---|
| <img src="docs/screenshots/1-apps-iphone.png" width="240"> | <img src="docs/screenshots/2-install-iphone.png" width="240"> | <img src="docs/screenshots/3-register-iphone.png" width="240"> |

Admin: [devices](docs/screenshots/4-admin-devices.png) · [sources & versions](docs/screenshots/5-admin-sources.png) · [dark mode](docs/screenshots/6-apps-iphone-dark.png)

| Doc | |
|---|---|
| [docs/install/](docs/install/README.md) | **Installation guides**: prerequisites, Apple signing, Authentik/Keycloak, Docker Compose, Kubernetes, first run, operations, troubleshooting, local development |
| [ROADMAP.md](ROADMAP.md) | Principles, status, known gaps, planned enhancements |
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
git clone https://github.com/nikpcenicni/ipa-store.git && cd ipa-store/docker
cp .env.example .env && $EDITOR .env      # see docs/install/04-docker-compose.md
docker compose up -d --build
```

## Tests
```bash
cd backend && pip install -r requirements-dev.txt && python -m pytest -q   # backend
python3 -m pytest -q tests/                                                 # export validator
cd frontend && npm ci && npm run build                                      # frontend
BASE_URL=http://localhost:8080 scripts/smoke.sh                             # against a running dev stack (ALLOW_DEV_LOGIN=1)
```

# AGENTS.md

Guidance for AI coding agents (any tool, any model provider) working in this repository.

## Project in one paragraph
Self-hosted iOS **Ad Hoc** app store for fewer than 20 users. FastAPI + SQLite backend (`backend/`), React SPA (`frontend/`), Caddy and Docker Compose (`docker/`), Helm chart (`deploy/helm/`). The HTTP contract is [`docs/api-contract.md`](docs/api-contract.md), and principles, status and gaps are in [`ROADMAP.md`](ROADMAP.md).

## Hard rules (never break, never "temporarily" relax)
1. Ad Hoc only. No Enterprise certificates, no shared or leaked certificates, no code that assumes them.
2. Approving a device must trigger re-signing of **every** published app (`resign_all` job, chained after `apple_sync` when automation is on). Keep `POST /api/admin/resign-all`.
3. Apple Developer Portal automation is **opt-in only** (`ASC_ENABLED`, off by default) and goes **only** through the official App Store Connect API with an API key. Never browser-automate or scrape the portal. The manual path (export file + human steps) must keep working when automation is off.
4. Never read, print, copy, hash, or commit `.p12` / `.mobileprovision` / `.p8` contents. The one exception is `backend/app/services/asc.py`, which may read the `.p8` API key to sign tokens and **write** the store-managed profile and `.p12` it obtains from Apple. Everything else (and `asc.py` when reading) uses **paths** and `os.path.exists` / `stat` only. Never log or return key, certificate, profile or token contents, or `P12_PASSWORD`.
5. OIDC login and device enrollment stay decoupled through the single-use registration token.
6. Device quota: block approval at `DEVICE_LIMIT` (100) counted as approved + disabled; warn at `DEVICE_WARN` (80).
7. Outbound fetches only to `SOURCE_ALLOWED_HOSTS`, checked on every redirect hop. `subprocess` with `shell=False` only.
8. Never commit secrets, `.env`, certificates, `node_modules/`, `dist/` or databases.

## Layout and ownership
| Area | Path | Check before finishing |
|---|---|---|
| Backend | `backend/` | `cd backend && python -m pytest -q` |
| Frontend | `frontend/` | `cd frontend && npm run build && npx vitest run` |
| Compose and Caddy | `docker/` | `docker compose -f docker/docker-compose.yml config -q` (with a `.env`) |
| Helm | `deploy/helm/ipa-store/` | `helm lint ... --set baseUrl=https://x.example --set certs.existingSecret=c` |
| Scripts and tests | `scripts/`, `tests/` | `python3 -m pytest -q tests/`, `bash -n scripts/*.sh` |
| Docs | `docs/` | links resolve; commands are real |

When you change an API shape, update `docs/api-contract.md` **first**, then the backend, frontend and `scripts/smoke.sh` in the same change.

## Skills
Reusable task playbooks live in [`.agents/skills/`](.agents/skills/) (`SKILL.md` format: YAML front matter with `name` and `description`, then instructions). Load the one that matches the task:

| Skill | Use when |
|---|---|
| [`team-build`](.agents/skills/team-build/SKILL.md) | Large multi-area work: split across parallel agents with directory ownership |
| [`backend-change`](.agents/skills/backend-change/SKILL.md) | Any change under `backend/` |
| [`frontend-change`](.agents/skills/frontend-change/SKILL.md) | Any change under `frontend/` |
| [`deploy-config`](.agents/skills/deploy-config/SKILL.md) | Compose, Caddy, Helm, CI |
| [`constraint-review`](.agents/skills/constraint-review/SKILL.md) | Before merging anything: hard rules and security review |
| [`device-batch`](.agents/skills/device-batch/SKILL.md) | Helping an operator through an approval batch (human steps marked) |
| [`release`](.agents/skills/release/SKILL.md) | Tagging a version, images, chart version |

## Model selection
Skills declare a capability tier in `metadata.model-tier`: `reasoning`, `balanced` or `fast`. [`.agents/models.yaml`](.agents/models.yaml) maps each tier to an **ordered preference list**. Use the first model your tooling can reach, and fall back down the list (and then to the next tier up) if none is available. Override per run with `AGENT_MODEL_REASONING`, `AGENT_MODEL_BALANCED` and `AGENT_MODEL_FAST`.

## Commit style
Conventional, imperative subject lines scoped by area: `backend: add source sync scheduler`, `helm: expose metrics via ServiceMonitor`, `docs: ...`. One logical change per commit. Never add tool or model attribution trailers.

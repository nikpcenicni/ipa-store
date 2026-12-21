---
name: deploy-config
description: Change Docker Compose, the Caddyfile, the Helm chart or CI workflows while keeping routing, TLS and certificate handling consistent across all deployment paths. Use for edits under docker/, deploy/ or .github/.
metadata:
  model-tier: balanced
---

# Deployment config change

## Keep these in sync
| Concern | Compose / Caddy | Helm | Docs |
|---|---|---|---|
| Backend paths | `@backend` matcher in `docker/Caddyfile` | `ipa-store.backendPaths` in `_helpers.tpl` | `docs/install/05-kubernetes.md › Routing`, contract topology |
| Env vars | `docker/.env.example` | `configmap.yaml` / `secret.yaml`, `values.yaml` | `docs/install/04-docker-compose.md`, contract |
| Certs | `${CERTS_DIR}:/certs:ro` bind mount | `certs.existingSecret`, no `subPath`; whole Secret mounted when `config.asc.enabled` | `docs/install/02-apple-signing.md` |
| App Store Connect | `ASC_*` in `.env.example` | `config.asc.*`, `certs.ascKeyKey` | `docs/install/02-apple-signing.md §2.7` |
| Body size / timeouts | `request_body max_size`, transport timeouts | ingress annotations, HTTPRoute timeouts | troubleshooting |

## Rules
- The backend is single-instance (SQLite, in-process jobs): `replicas: 1`, `Recreate`. Never add an HPA or a second replica.
- `BASE_URL` / `baseUrl` must be https outside of local dev. Dev-only conveniences (`ALLOW_DEV_LOGIN`, plain-HTTP :8080) stay in `docker-compose.dev.yml` and are off by default in Helm.
- Never create a Secret containing signing material from chart values, and never bake certs into images.
- `/metrics` is not publicly routed by default.

## Checks
```bash
cp docker/.env.example docker/.env && docker compose -f docker/docker-compose.yml -f docker/docker-compose.dev.yml config -q; rm docker/.env
helm lint deploy/helm/ipa-store --set baseUrl=https://x.example --set certs.existingSecret=c
helm template t deploy/helm/ipa-store --set baseUrl=https://x.example --set certs.existingSecret=c --set ingress.enabled=true
```
For Caddy changes, also run `docker run --rm -v $PWD/docker/Caddyfile:/etc/caddy/Caddyfile caddy:2 caddy validate --config /etc/caddy/Caddyfile` where Docker is available. Do not bump `Chart.yaml` versions: the chart is released in lockstep with the app (`scripts/version.py bump`); add a CHANGELOG entry instead, marked **Breaking** if a values key is renamed or removed.

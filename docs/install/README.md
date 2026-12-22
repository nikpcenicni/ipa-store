# Installation guides

Pick one deployment path. Every path needs the same three external things: a domain with HTTPS, an Apple Developer account (for Ad Hoc signing), and an OIDC identity provider.

| Step | Guide | Time |
|---|---|---|
| 1 | [Prerequisites](01-prerequisites.md): domain, server, accounts, sizing | 15 min |
| 2 | [Apple signing material](02-apple-signing.md): Distribution certificate, App ID, Ad Hoc profile | 30 min |
| 3 | Identity provider: [Authentik](03-oidc-authentik.md) **or** [Keycloak](03-oidc-keycloak.md) | 20 min |
| 4a | [Docker Compose](04-docker-compose.md): a single Linux host, recommended | 20 min |
| 4b | [Kubernetes (Helm)](05-kubernetes.md): an existing cluster | 30 min |
| 5 | [First run](06-first-run.md): first admin, first device, first app | 20 min |
| 6 | [Operations](07-operations.md): backups, upgrades, yearly renewals, monitoring | reference |
| 7 | [Troubleshooting](08-troubleshooting.md) | reference |
| 8 | [iPhone and iPad app](10-ios-app.md): the store as a native app (optional) | 10 min |
| 9 | [App sync](11-app-sync.md): read installed versions from the devices (optional) | 30 min |
| dev | [Local development](09-local-development.md): run without certs or an IdP | 10 min |

Background reading: [https.md](../https.md) (why TLS is mandatory), [apple-portal-steps.md](../apple-portal-steps.md) (exact portal click-path), [ip-responsibility.md](../ip-responsibility.md) (what you may distribute).

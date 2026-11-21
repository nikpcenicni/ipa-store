# Roadmap

Self-hosted iOS **Ad Hoc** app store for a small private group (fewer than 20 users).

## Principles (non-negotiable)

1. **Ad Hoc distribution only.** No Enterprise certificates, no shared or leaked certificates.
2. **Re-sign every published app whenever a device is approved.** The provisioning profile embeds the device list. An IPA signed with an older profile will not install on a newly added device.
3. **Apple Developer Portal work stays manual.** Device import, profile regeneration and certificate export are done by a human. The project never calls the portal or the App Store Connect API.
4. **Signing material lives outside the repository.** The application only knows the *paths* of the `.p12` and `.mobileprovision` (environment variables) and never reads their contents. The signing tool reads them.
5. **Login and device enrollment are decoupled.** OIDC login issues a one-time registration token, which is embedded in the enrollment profile URL. The device reports its UDID with that token, never with a session.
6. **Respect Apple's device quota.** Approval is blocked at 100 counted devices, with a warning at 80. Disabled devices still count until the membership year renews.

## Architecture

```
iPhone / browser ──HTTPS──> reverse proxy (Caddy, or Kubernetes Ingress / Gateway)
                              ├─ /api /auth /register/profile /register/udid /manifest /ipas /healthz ──> backend (FastAPI + SQLite + zsign)
                              └─ everything else ──> frontend (React SPA on nginx)
```

The HTTP contract is in [docs/api-contract.md](docs/api-contract.md).

## Milestone 1: MVP
- [ ] Backend: data model, OIDC login, admin role from a claim, CSRF header guard
- [ ] Enrollment: `.mobileconfig` profile service, one-time token, UDID callback, pending devices
- [ ] Admin devices: approve / reject / disable, quota (100 hard, 80 warn), Apple batch-import export
- [ ] Signing: zsign wrapper, job runner, automatic re-sign-all on approval, manual re-sign-all
- [ ] Sources: AltStore-format sync with ETag and SHA-256 dedupe, host allowlist, manual IPA upload
- [ ] Install: signed, expiring manifest and IPA links, `itms-services://` install page
- [ ] Observability: Prometheus `/metrics`, Gotify and SMTP notifications
- [ ] Frontend: Register, Apps, Install, Admin Devices, Admin Sources
- [ ] Docker Compose + Caddy (automatic Let's Encrypt)
- [ ] Smoke test, Apple export validator, operator docs

## Later
- Kubernetes deployment
- Scheduled source sync

## Out of scope
- Enterprise or developer-certificate distribution, or anything that relies on shared certificates
- Automating the Apple Developer Portal or App Store Connect
- Circumventing App Store DRM or FairPlay encryption (see [docs/ip-responsibility.md](docs/ip-responsibility.md))
- Public or multi-tenant hosting

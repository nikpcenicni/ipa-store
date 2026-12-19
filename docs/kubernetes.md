# Kubernetes (Helm)

Chart: [`deploy/helm/ipa-store`](../deploy/helm/ipa-store). Docker Compose (`docker/`) remains the simplest option for a single host.

## Constraints baked into the chart
- **Backend is always 1 replica, `Recreate` strategy.** SQLite and the in-process sign-job runner do not support concurrency. RWO volumes are fine.
- **Certificates come from a Secret you create by hand.** They are never put in values files, and the chart never creates that Secret. It is mounted read-only at `/certs` **without `subPath`**, so an updated profile reaches the pod without a restart.
- **`baseUrl` must be `https://`.** Rendering fails otherwise, because iOS OTA install and the UDID profile service need publicly trusted TLS.
- **`/metrics` is not routed publicly** unless you set `ingress.exposeMetrics` or `httpRoute.exposeMetrics`. Use `serviceMonitor` instead.
- **Hardened backend pod:** runs as non-root (uid 10001), read-only root filesystem, all capabilities dropped, no service-account token. A size-limited `emptyDir` at `/tmp` takes spooled IPA uploads.

## Images
`.github/workflows/images.yml` builds and pushes `ghcr.io/<owner>/ipa-store-backend` and `-frontend` on pushes to `main` and on `v*` tags. The chart defaults to tag `appVersion`. Set `backend.image.tag` and `frontend.image.tag` to a tag that exists, such as `main` or `sha-xxxxxxx`. If the packages are private, add `imagePullSecrets`.

## Install
```bash
kubectl create namespace ipa-store

# 1. Signing material (Ad Hoc). Exported by hand from the Apple Developer Portal.
kubectl -n ipa-store create secret generic ipa-store-certs \
  --from-file=dist.p12=./dist.p12 \
  --from-file=adhoc.mobileprovision=./adhoc.mobileprovision

# 2. App secrets (or put them in values: secrets.*).
kubectl -n ipa-store create secret generic ipa-store-secrets \
  --from-literal=SESSION_SECRET="$(openssl rand -hex 32)" \
  --from-literal=OIDC_CLIENT_SECRET=... \
  --from-literal=P12_PASSWORD=...

# 3. Values
cat > my-values.yaml <<'YAML'
baseUrl: https://ipa.example.com
certs:
  existingSecret: ipa-store-certs
secrets:
  existingSecret: ipa-store-secrets
config:
  oidc:
    issuer: https://auth.example.com/application/o/ipa-store/
    clientId: ipa-store
  sourceAllowedHosts: github.com,objects.githubusercontent.com
backend:  {image: {tag: main}}
frontend: {image: {tag: main}}
ingress:
  enabled: true
  className: nginx
  annotations:
    cert-manager.io/cluster-issuer: letsencrypt
    nginx.ingress.kubernetes.io/proxy-body-size: "4g"
    nginx.ingress.kubernetes.io/proxy-read-timeout: "600"
    nginx.ingress.kubernetes.io/proxy-request-buffering: "off"
YAML

helm upgrade --install ipa-store deploy/helm/ipa-store -n ipa-store -f my-values.yaml
helm test ipa-store -n ipa-store
```

For the Gateway API, set `ingress.enabled: false` and `httpRoute.enabled: true` with `httpRoute.parentRefs`.

## Routing
| Path | Match | Service |
|---|---|---|
| `/api`, `/auth`, `/manifest`, `/ipas` | Prefix | backend |
| `/register/profile`, `/register/udid`, `/healthz` | Exact | backend |
| `/metrics` | Exact, only when `exposeMetrics` | backend |
| everything else (`/register`, `/apps`, `/admin/...`) | Prefix `/` | frontend |

## After each device-approval batch
1. Download the Apple import file from Admin → Devices, import it in the Apple Developer Portal and regenerate the Ad Hoc profile ([apple-portal-steps.md](apple-portal-steps.md)).
2. Replace the profile in the Secret:
   ```bash
   kubectl -n ipa-store create secret generic ipa-store-certs \
     --from-file=dist.p12=./dist.p12 --from-file=adhoc.mobileprovision=./adhoc.mobileprovision \
     --dry-run=client -o yaml | kubectl apply -f -
   ```
3. Wait about 2 minutes for the kubelet to sync the mounted Secret, then click **Re-sign all apps**.

## Not bundled
Authentik/Keycloak and Gotify: install them with their own official charts and point `config.oidc.*` and `config.gotifyUrl` at them.

## Backups
Back up the `*-data` PVC (SQLite) and, optionally, `*-storage` (IPAs can be re-downloaded or re-signed). Both PVCs carry `helm.sh/resource-policy: keep`, as does the generated app Secret, so `helm uninstall` does not delete your data.

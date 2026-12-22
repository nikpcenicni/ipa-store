# 4b. Install on Kubernetes (Helm)

Chart: [`deploy/helm/ipa-store`](../../deploy/helm/ipa-store). For a single host, [Docker Compose](04-docker-compose.md) is simpler.

## What the chart deploys
| Resource | Notes |
|---|---|
| Deployment `*-backend` | **Always 1 replica, `Recreate` strategy.** SQLite and the in-process job runner do not support more. Non-root (uid 10001), read-only root filesystem, all capabilities dropped, no service-account token. |
| Deployment `*-frontend` | nginx serving the SPA; can be scaled |
| PVCs `*-data` (1 Gi), `*-storage` (20 Gi) | RWO is enough; both kept on `helm uninstall` |
| ConfigMap `*-config`, Secret `*-secrets` | non-secret and secret env vars (the Secret can be your own) |
| Ingress **or** HTTPRoute | same path split as the Caddy setup; `/metrics` is not exposed unless you ask |
| ServiceMonitor, NetworkPolicy | optional |
| Pod `*-test-healthz` | `helm test` hook |

The signing files come from a Secret **you** create. The chart never creates it, and it is mounted **without `subPath`**, so replacing the profile reaches the running pod without a restart.

## Prerequisites
- Kubernetes 1.27+ and `helm` 3.14+
- An ingress controller (e.g. ingress-nginx, Traefik) **or** a Gateway API implementation (e.g. Envoy Gateway, Cilium, Istio)
- [cert-manager](https://cert-manager.io) with a Let's Encrypt `ClusterIssuer`, or another way to get a publicly trusted certificate
- A default StorageClass (or set `persistence.*.storageClass`)
- Container images. Every release publishes `ghcr.io/<owner>/ipa-store-backend` and `-frontend` tagged `X.Y.Z`, `X.Y` and (from 1.0.0) `X`, plus `latest` for the newest final release. Builds of `main` are tagged `main` and `sha-<short>` and are for testing only. The chart defaults to the image tag equal to its `appVersion`, so a released chart pulls matching images. Or build and push them yourself:
  ```bash
  docker build -t registry.example.com/ipa-store-backend:1.0.0 backend && docker push registry.example.com/ipa-store-backend:1.0.0
  docker build -t registry.example.com/ipa-store-frontend:1.0.0 frontend && docker push registry.example.com/ipa-store-frontend:1.0.0
  ```

## 1. Namespace
```bash
kubectl create namespace ipa-store
```

## 2. TLS issuer (skip if you already have one)
```yaml
# letsencrypt.yaml
apiVersion: cert-manager.io/v1
kind: ClusterIssuer
metadata: {name: letsencrypt}
spec:
  acme:
    server: https://acme-v02.api.letsencrypt.org/directory
    email: you@example.com
    privateKeySecretRef: {name: letsencrypt-account}
    solvers:
      - http01:
          ingress: {ingressClassName: nginx}
```
```bash
kubectl apply -f letsencrypt.yaml
```

## 3. Create the Secrets
Signing material, from [02-apple-signing.md](02-apple-signing.md):
```bash
kubectl -n ipa-store create secret generic ipa-store-certs \
  --from-file=dist.p12=./dist.p12 \
  --from-file=adhoc.mobileprovision=./adhoc.mobileprovision
```
Application secrets:
```bash
kubectl -n ipa-store create secret generic ipa-store-secrets \
  --from-literal=SESSION_SECRET="$(openssl rand -hex 32)" \
  --from-literal=OIDC_CLIENT_SECRET='<from your IdP>' \
  --from-literal=P12_PASSWORD='<p12 export password>'
# optional keys: METRICS_TOKEN, GOTIFY_TOKEN, SMTP_PASSWORD, GITHUB_TOKEN
```
If the GHCR packages are private, add a pull secret:
```bash
kubectl -n ipa-store create secret docker-registry ghcr \
  --docker-server=ghcr.io --docker-username=<github user> --docker-password=<PAT with read:packages>
```

## 4. Values
```yaml
# my-values.yaml
baseUrl: https://ipa.example.com

certs:
  existingSecret: ipa-store-certs
secrets:
  existingSecret: ipa-store-secrets

config:
  oidc:
    issuer: https://auth.example.com/application/o/ipa-store/
    clientId: ipa-store
    scopes: openid email profile
    roleClaim: groups
    adminValue: ipa-store-admins
    # rpLogout: true   # default; register https://ipa.example.com/ as a post-logout redirect URI at the IdP
  sourceAllowedHosts: github.com,objects.githubusercontent.com
  # sourceSyncHours: 6        # sources sync by themselves; 0 turns it off
  # expiryWarnDays: 30        # warn before the certificate or profile expires
  # rateLimitPerMinute: 30    # login and enrollment requests per client IP; raise it behind a tunnel or CDN
  # gotifyUrl: https://gotify.example.com
  # smtp: {host: smtp.example.com, port: 587, user: store@example.com, from: store@example.com, notifyEmailTo: you@example.com}

# backend.image.tag and frontend.image.tag default to the chart's appVersion (the release you install).
# Override only to test a main build: backend: {image: {tag: main}}
# imagePullSecrets: [{name: ghcr}]

persistence:
  storage: {size: 20Gi}

ingress:
  enabled: true
  className: nginx
  annotations:
    cert-manager.io/cluster-issuer: letsencrypt
    nginx.ingress.kubernetes.io/proxy-body-size: "4g"
    nginx.ingress.kubernetes.io/proxy-read-timeout: "600"
    nginx.ingress.kubernetes.io/proxy-send-timeout: "600"
    nginx.ingress.kubernetes.io/proxy-request-buffering: "off"
```

**Gateway API** instead of Ingress:
```yaml
ingress: {enabled: false}
httpRoute:
  enabled: true
  parentRefs:
    - {name: public-gateway, namespace: gateway-system, sectionName: https}
```
TLS is then configured on the Gateway listener.

All options are documented in [`values.yaml`](../../deploy/helm/ipa-store/values.yaml).

## 5. Install
From the published chart (recommended; pin the version, see [CHANGELOG.md](../../CHANGELOG.md)):
```bash
helm upgrade --install ipa-store oci://ghcr.io/nikpcenicni/charts/ipa-store --version 0.4.0 -n ipa-store -f my-values.yaml
kubectl -n ipa-store rollout status deploy/ipa-store-backend
helm test ipa-store -n ipa-store
```
Or from a checkout of the matching tag (`git checkout v0.4.0`):
```bash
helm upgrade --install ipa-store deploy/helm/ipa-store -n ipa-store -f my-values.yaml
kubectl -n ipa-store rollout status deploy/ipa-store-backend
helm test ipa-store -n ipa-store
```
Rendering fails early, with a clear message, if `baseUrl` is missing or not `https://`, or if `certs.existingSecret` is not set.

## 6. Verify
```bash
kubectl -n ipa-store get pods,pvc,ingress
kubectl -n ipa-store get certificate                    # READY=True (cert-manager)
curl -fsS https://ipa.example.com/healthz
kubectl -n ipa-store exec deploy/ipa-store-backend -- ls -l /certs
```
Continue with [06-first-run.md](06-first-run.md).

## Routing
| Path | Match | Service |
|---|---|---|
| `/api`, `/auth`, `/manifest`, `/ipas` | Prefix | backend |
| `/register/profile`, `/register/udid`, `/healthz` | Exact | backend |
| `/metrics` | Exact, only with `ingress.exposeMetrics` / `httpRoute.exposeMetrics` | backend |
| everything else (`/register`, `/apps`, `/admin/...`) | Prefix `/` | frontend |

No ingress or route enabled? NOTES.txt prints the same table so you can wire up your own.

## Replacing the profile after approving devices
Only needed without App Store Connect automation.

> These commands replace the **whole** Secret. Add every other file yours holds, or it is gone: `--from-file=AuthKey.p8=…` with App Store Connect automation, and `--from-file=mdm-push.pem=… --from-file=mdm-push.key=…` with [app sync](11-app-sync.md). `kubectl -n ipa-store describe secret ipa-store-certs` lists what is in it.

```bash
kubectl -n ipa-store create secret generic ipa-store-certs \
  --from-file=dist.p12=./dist.p12 --from-file=adhoc.mobileprovision=./adhoc.mobileprovision \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl -n ipa-store exec deploy/ipa-store-backend -- sha256sum /certs/adhoc.mobileprovision   # repeat until it matches your new file (usually < 2 min)
```
Then click **Admin → Sources → Re-sign all apps**. Admin pages also show a reminder with the same button until every published app is signed with the new profile.

## Optional: App Store Connect automation
As above, this replaces the whole Secret: include the app sync files too if you use it.
```bash
kubectl -n ipa-store create secret generic ipa-store-certs \
  --from-file=AuthKey.p8=./AuthKey_ABC123DEFG.p8 \
  [--from-file=dist.p12=./dist.p12 --from-file=adhoc.mobileprovision=./adhoc.mobileprovision] \
  --dry-run=client -o yaml | kubectl apply -f -
```
```yaml
config:
  asc:
    enabled: true
    keyId: ABC123DEFG
    issuerId: 69a6de70-xxxx-xxxx-xxxx-5b8c7c11a4d1   # "" for an individual key
    bundleId: "*"
    # certificateId: ""                              # only if several distribution certificates exist
persistence:
  data: {enabled: true}                              # generated profile/.p12 live in /data/signing
```
With automation on, the whole certs Secret is mounted, so `dist.p12` and `adhoc.mobileprovision` are optional: the store can generate both. You no longer need to replace the profile Secret after approvals. See [02 §2.7](02-apple-signing.md#27-optional-automate-with-the-app-store-connect-api).

## Optional: app sync
```yaml
config:
  mdm:
    enabled: true
    syncHours: 24
```
The certs Secret must also hold `mdm-push.pem` and `mdm-push.key`. The guide, with how to get them: [11-app-sync.md](11-app-sync.md).

## Metrics
```yaml
serviceMonitor:
  enabled: true
  labels: {release: kube-prometheus-stack}
  bearerTokenSecret: {name: ipa-store-secrets, key: METRICS_TOKEN}   # only if METRICS_TOKEN is set
```

## NetworkPolicy
```yaml
networkPolicy:
  enabled: true
  ingressFrom:
    - namespaceSelector: {matchLabels: {kubernetes.io/metadata.name: ingress-nginx}}
  backendExtraFrom:
    - namespaceSelector: {matchLabels: {kubernetes.io/metadata.name: monitoring}}
```
Only ingress traffic is restricted. The backend still needs egress to your IdP, SMTP or Gotify, and your source hosts.
Enable it: the backend's rate limit (`config.rateLimitPerMinute`) trusts that requests come through the ingress or
gateway ([Operations › Rate limiting](07-operations.md#rate-limiting)).

## Identity provider and Gotify
These are not bundled. Install them with their official charts and point `config.oidc.*` and `config.gotifyUrl` at them.

## Uninstall
```bash
helm uninstall ipa-store -n ipa-store
# PVCs and the generated Secret are kept on purpose. Delete them only once you have a backup:
kubectl -n ipa-store delete pvc ipa-store-data ipa-store-storage
```

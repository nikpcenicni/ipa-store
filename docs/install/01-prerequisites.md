# 1. Prerequisites

## Accounts
| What | Why | Notes |
|---|---|---|
| **Apple Developer Program** membership (paid, individual or organization) | Ad Hoc signing | Free accounts cannot create Ad Hoc profiles. The device quota is **100 per device type per membership year**. |
| **OIDC identity provider** | User login, admin role | Authentik or Keycloak (guides included). Any provider that can put a group or role list into a claim also works. |
| **Domain name** you control | HTTPS for the store | iOS only installs over-the-air apps from hosts with a **publicly trusted** TLS certificate. Self-signed certificates do not work. |

## Host
For Docker Compose, a single Linux VM or box is enough:

| | Minimum | Comfortable |
|---|---|---|
| CPU | 1 vCPU | 2 vCPU (signing is CPU-bound for a few seconds per app) |
| RAM | 1 GB | 2 GB (4 GB if you also run Authentik on the same host) |
| Disk | 10 GB | 2× the total size of the IPAs you host (a raw and a signed copy of each) + 5 GB |
| OS | Any Linux with Docker Engine 24+ and Compose v2.24+ | Ubuntu 24.04 LTS or Debian 12 |
| Arch | amd64 | amd64 (arm64 works if you build the images yourself) |

For Kubernetes, see [05-kubernetes.md](05-kubernetes.md#prerequisites).

## Network
- **Inbound TCP 80 and 443** from the internet (or at least from wherever your iPhones are). Port 80 is needed for the Let's Encrypt HTTP-01 challenge.
- **DNS:** an `A` (and `AAAA` if you use IPv6) record, e.g. `ipa.example.com`, pointing at the host. If you run Authentik on the same host, add `auth.example.com` too.
- **Outbound HTTPS** to your identity provider, Let's Encrypt, every host your app sources download from, and Apple: `api.appstoreconnect.apple.com` with App Store Connect automation, `api.push.apple.com` with [app sync](11-app-sync.md).

If the store must not be public, it can stay behind a VPN (WireGuard or Tailscale). The phones still need a publicly trusted certificate, though, so use a DNS-01 challenge. See [https.md](../https.md).

## Workstation tools
- `git`, `openssl`, `curl`
- A Mac with Keychain Access **or** OpenSSL is enough to create the signing certificate. Both paths are in [02-apple-signing.md](02-apple-signing.md).
- `kubectl` and `helm` 3.14+ for the Kubernetes path.

## Decide before you start
| Decision | Default | Where it is set |
|---|---|---|
| Public URL | `https://ipa.example.com` | `BASE_URL` (Compose) / `baseUrl` (Helm) |
| Admin group name in the IdP | `ipa-store-admins` | `OIDC_ADMIN_VALUE` |
| Where signing files live on the host | `/srv/ipa-store/certs` | `CERTS_DIR` |
| Which hosts app sources may download from | none | `SOURCE_ALLOWED_HOSTS` |

Next: [2. Apple signing material](02-apple-signing.md)

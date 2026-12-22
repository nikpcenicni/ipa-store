# 3. Identity provider: Authentik

You can use an existing Authentik instance, or run one next to the store with the Compose `authentik` profile.

The store needs:
- the **issuer URL**, client ID and client secret
- a claim (default `groups`) that contains `ipa-store-admins` for admins
- the redirect URI `https://<store-domain>/auth/callback`
- the post-logout redirect URI `https://<store-domain>/` (logging out of the store also logs out of Authentik)

## 3.1 Run Authentik with the store (optional)
Skip this if you already run Authentik.

1. In `docker/.env` set strong values:
   ```bash
   PG_PASS=$(openssl rand -hex 24)
   AUTHENTIK_SECRET_KEY=$(openssl rand -hex 50)
   AUTHENTIK_TAG=<current release from https://goauthentik.io/docs/releases>
   ```
2. Give Authentik its own hostname behind Caddy so it gets HTTPS too. Append to `docker/Caddyfile`:
   ```caddy
   auth.example.com {
   	reverse_proxy authentik-server:9000
   }
   ```
   and remove the `ports:` section of `authentik-server` in `docker/docker-compose.yml`, so it is only reachable through Caddy.
3. Start it with the rest of the stack: `docker compose --profile authentik up -d`.
4. Open `https://auth.example.com/if/flow/initial-setup/` and set the `akadmin` password.

## 3.2 Create the admin group
**Directory → Groups → Create**: name `ipa-store-admins`. Open the group → **Users** → **Add existing user** → add yourself.

Regular users need no group. Any user who can log in can register devices and install apps, so control who can log in (see 3.5).

## 3.3 Create the provider and application
**Applications → Applications → Create with Provider** (wizard):

1. **Application**: name `IPA Store`, slug `ipa-store`, launch URL `https://ipa.example.com/`.
2. **Provider type**: OAuth2/OpenID Provider.
3. **Provider**:
   - Authorization flow: `default-provider-authorization-implicit-consent` (or explicit consent if you prefer)
   - Client type: **Confidential**
   - Copy **Client ID** and **Client Secret**
   - Redirect URIs: `strict` → `https://ipa.example.com/auth/callback`
   - Post-logout redirect: add a second redirect URI, `strict` → `https://ipa.example.com/`, and set its type to
     **Logout** / **Post logout** where your Authentik release offers a type. Releases without that setting end the session and
     show their own "logged out" page instead of returning to the store, which is fine
   - Invalidation flow: `default-provider-invalidation-flow` (what Authentik shows when the store logs a user out)
   - Signing key: `authentik Self-signed Certificate` (signs tokens; unrelated to HTTPS)
   - Advanced protocol settings → Scopes: make sure `openid`, `email` and `profile` are selected
4. **Submit**.

The issuer is `https://auth.example.com/application/o/ipa-store/`. Check it by opening `https://auth.example.com/application/o/ipa-store/.well-known/openid-configuration`.

## 3.4 Make sure the `groups` claim is sent
Recent Authentik releases include `groups` in the default `profile` scope mapping. To check:

1. **Applications → Providers → ipa-store → Preview**, pick your user. If the output contains `"groups": [..., "ipa-store-admins"]`, you are done. Use `OIDC_SCOPES=openid email profile`.
2. If it doesn't:
   - **Customization → Property Mappings → Create → Scope Mapping**: name `ipa-store groups`, scope name `groups`, expression:
     ```python
     return {"groups": [g.name for g in request.user.ak_groups.all()]}
     ```
   - Add it to the provider's selected scopes, then use `OIDC_SCOPES=openid email profile groups`.

## 3.5 Restrict who can log in (recommended)
Create a group `ipa-store-users` with the people allowed in. Then **Applications → ipa-store → Policy / Group / User Bindings → Bind existing policy/group** → group `ipa-store-users`, and bind `ipa-store-admins` as well. Users outside both groups are refused by Authentik before they reach the store.

## 3.6 Values for the store
| Variable | Value |
|---|---|
| `OIDC_ISSUER` | `https://auth.example.com/application/o/ipa-store/` (keep the trailing slash) |
| `OIDC_CLIENT_ID` | from 3.3 |
| `OIDC_CLIENT_SECRET` | from 3.3 (a secret: `.env` or a Kubernetes Secret) |
| `OIDC_SCOPES` | `openid email profile` (add `groups` if you created the mapping) |
| `OIDC_ROLE_CLAIM` | `groups` |
| `OIDC_ADMIN_VALUE` | `ipa-store-admins` |
| `OIDC_RP_LOGOUT` | `1` (default): **Log out** ends the Authentik session too, through the provider's `end-session` endpoint. `0` ends only the store's session, so the next login is silent |

The store only uses emails the provider marks verified (`email_verified` in the **Preview** from 3.4), because emails link devices to accounts. If your `email` scope mapping returns `"email_verified": false`, either verify emails in Authentik and adjust the mapping, or set `OIDC_REQUIRE_EMAIL_VERIFIED=0` and make sure users cannot change their own email.

Admin status is recomputed at **every login**, and a login lasts `SESSION_MAX_AGE` (12 hours by default) however active the user is. The [iPhone and iPad app](10-ios-app.md) stays signed in for `APP_TOKEN_MAX_AGE` (30 days), but its admin pages also end after `SESSION_MAX_AGE`. Removing someone from the group, or from the IdP, therefore takes effect within that time on the web; in the app, a removed user can still browse and install until their sign-in ends. Log everyone out at once by restarting the backend with a new `SESSION_SECRET` if it is urgent.

Next: [4a. Docker Compose](04-docker-compose.md) or [4b. Kubernetes](05-kubernetes.md)

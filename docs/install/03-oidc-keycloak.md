# 3. Identity provider: Keycloak

## 3.1 Realm
Use an existing realm or create one: **Create realm** → name `home`. The issuer is then `https://kc.example.com/realms/home`.

## 3.2 Client
**Clients → Create client**:
1. Client type **OpenID Connect**, client ID `ipa-store` → **Next**.
2. **Client authentication: On**. Authentication flow: **Standard flow** only (untick Direct access grants) → **Next**.
3. Root URL `https://ipa.example.com`
   Valid redirect URIs `https://ipa.example.com/auth/callback`
   Valid post logout redirect URIs `https://ipa.example.com/` (needed: **Log out** in the store also ends the Keycloak
   session and returns here; without it Keycloak shows *Invalid redirect uri*)
   Web origins `https://ipa.example.com`
4. **Save** → **Credentials** tab → copy the **Client secret**.

The store uses PKCE (S256) automatically. Under **Advanced → Proof Key for Code Exchange Code Challenge Method** you may set `S256` to enforce it.

## 3.3 Groups claim
1. **Groups → Create group** `ipa-store-admins`. Add your user: **Users → you → Groups → Join group**.
2. **Client scopes → Create client scope**: name `groups`, type **Default**, protocol OpenID Connect, **Include in token scope: On** → **Save**.
3. In that scope → **Mappers → Configure a new mapper → Group Membership**:
   - Name `groups`, Token claim name `groups`
   - **Full group path: Off** (otherwise the value is `/ipa-store-admins`)
   - Add to ID token: On; Add to userinfo: On → **Save**
4. **Clients → ipa-store → Client scopes → Add client scope** → `groups` → **Add → Default**.

Check it: **Clients → ipa-store → Client scopes → Evaluate** → pick your user → **Generated ID token** should contain `"groups": ["ipa-store-admins"]`.

## 3.4 Values for the store
| Variable | Value |
|---|---|
| `OIDC_ISSUER` | `https://kc.example.com/realms/home` |
| `OIDC_CLIENT_ID` | `ipa-store` |
| `OIDC_CLIENT_SECRET` | from 3.2 |
| `OIDC_SCOPES` | `openid email profile` (the `groups` scope is a default scope, so it is always included) |
| `OIDC_ROLE_CLAIM` | `groups` |
| `OIDC_ADMIN_VALUE` | `ipa-store-admins` |
| `OIDC_RP_LOGOUT` | `1` (default): **Log out** ends the Keycloak session too (`end_session_endpoint`, with `id_token_hint` when the ID token is small enough to keep in the session cookie, else `client_id`). `0` ends only the store's session |

The store only uses emails Keycloak marks verified (`email_verified`), because emails link devices to accounts. Tick **Email verified** on users you create by hand, or turn on **Realm settings → Login → Verify email**. If you cannot, set `OIDC_REQUIRE_EMAIL_VERIFIED=0`, but then make sure users cannot change their own email.

Using realm roles instead of groups? Add a **User Realm Role** mapper with claim name `roles`, multivalued, then set `OIDC_ROLE_CLAIM=roles` and `OIDC_ADMIN_VALUE=<role name>`.

To restrict who may log in at all, give the client a dedicated authentication flow with a condition on group or role membership. Otherwise any realm user can log in and register devices. Approval is still required before anything installs.

Next: [4a. Docker Compose](04-docker-compose.md) or [4b. Kubernetes](05-kubernetes.md)

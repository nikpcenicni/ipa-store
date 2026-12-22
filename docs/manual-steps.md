# Manual steps (cannot be automated)

These are the steps a human has to do. The detailed walkthroughs are in [install/](install/README.md).

## 1. OIDC provider (Authentik example)
1. Run Authentik (`docker compose --profile authentik up -d`, set `PG_PASS` and `AUTHENTIK_SECRET_KEY` first) and complete `/if/flow/initial-setup/`.
2. **Directory → Groups → Create** group `ipa-store-admins`; add admin users. Other users need no group.
3. **Applications → Create with Provider** → OAuth2/OpenID Provider:
   - Client type **Confidential**; copy **Client ID** and **Client Secret**.
   - **Redirect URI (strict):** `{BASE_URL}/auth/callback`, e.g. `https://ipa.example.com/auth/callback`.
   - Add a second redirect URI for logout, `{BASE_URL}/` ([install/03-oidc-authentik.md §3.3](install/03-oidc-authentik.md#33-create-the-provider-and-application)), or set `OIDC_RP_LOGOUT=0`.
   - Scopes: `openid`, `email`, `profile`, plus a scope mapping that exposes groups. Authentik's default `profile` scope does **not** include `groups` as a claim in all versions: create **Customization → Property Mappings → Scope Mapping** named `groups` with scope name `groups` and expression `return {"groups": [g.name for g in request.user.ak_groups.all()]}`, then add it to the provider's selected scopes.
   - Issuer is `https://auth.example.com/application/o/<app-slug>/` → `OIDC_ISSUER` (with trailing slash).
4. Put into `docker/.env`: `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET`, `OIDC_SCOPES=openid email profile groups`, `OIDC_ROLE_CLAIM=groups`, `OIDC_ADMIN_VALUE=ipa-store-admins`.
5. Keycloak works too: add a groups mapper (token claim `groups`) and set the same variables.

## 2. Signing material (Apple Developer Portal)
1. Portal → Certificates → create/download an **Apple Distribution** certificate; export it with its private key from Keychain Access as **`dist.p12`** (set a password → `P12_PASSWORD`).
2. Create an **App ID** wildcard (or per-app) and an **Ad Hoc** provisioning profile containing that certificate and your devices; download as **`adhoc.mobileprovision`**. See `apple-portal-steps.md`.
3. Place both in a directory **outside the repo** (e.g. `/srv/ipa-store/certs`), owned by uid `10001` (the backend container user), directory `0700`, files `0400` ([install/02-apple-signing.md §2.6](install/02-apple-signing.md#26-put-the-files-on-the-server)), and set `CERTS_DIR` to it. Compose mounts it read-only at `/certs`; `P12_PATH`/`PROV_PATH` default to `/certs/dist.p12` and `/certs/adhoc.mobileprovision`. Never commit these files.

## 3. Per approval batch (repeat every time devices are approved)
Skip this section if App Store Connect automation is enabled: it registers devices, regenerates the profile and re-signs by itself.

1. Admin approves devices in the UI (a re-sign job starts, but it uses the *old* profile — it's not useful yet).
2. Download `apple-devices.txt` (**Admin → Devices → Download Apple import file**).
3. Import into the Apple portal (`apple-portal-steps.md` §A).
4. Regenerate/download the Ad Hoc profile (§B).
5. Replace the file at `$CERTS_DIR/adhoc.mobileprovision` (same filename).
6. Click **Admin → Sources → Re-sign all apps** (or `POST /api/admin/resign-all`). Wait for the job to succeed.
7. Tell the new user to reinstall apps.

## 4. Real-device test (iPhone)
1. Open `https://<domain>/register` in **Safari**, log in, tap register → allow profile download.
2. Settings → **Profile Downloaded** → Install. Safari returns to the store (pending status). Confirm the device shows as pending in Admin → Devices.
3. Approve, run the batch loop above.
4. On the iPhone open an app's install page and tap **Install**. Ad Hoc apps need no "trust developer" step and no Developer Mode. Confirm the app launches.
5. The enrollment profile does not stay installed. If one is listed under Settings → General → VPN & Device Management, it can be removed.

## 5. HTTPS
Point DNS at the server, open 80/443, set `SITE_ADDRESS`/`BASE_URL`, start Caddy, and verify renewal — see `https.md`.

## 6. Optional: the iPhone and iPad app, and app sync
1. **App:** add `nikpcenicni/ipa-store` as a GitHub source, sign and publish it, and install it once from Safari ([install/10-ios-app.md](install/10-ios-app.md)).
2. **App sync:** get an MDM push certificate with your Apple Account, put it with the other certificates and set `MDM_ENABLED=1`. Each user then decides whether to install the profile ([install/11-app-sync.md](install/11-app-sync.md)). Renew the certificate every year with the same Apple Account.

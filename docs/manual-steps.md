# Manual steps (cannot be automated)

## 1. OIDC provider (Authentik example)
1. Run Authentik (`docker compose --profile authentik up -d`, set `PG_PASS` and `AUTHENTIK_SECRET_KEY` first) and complete `/if/flow/initial-setup/`.
2. **Directory → Groups → Create** group `ipa-store-admins`; add admin users. Other users need no group.
3. **Applications → Create with Provider** → OAuth2/OpenID Provider:
   - Client type **Confidential**; copy **Client ID** and **Client Secret**.
   - **Redirect URI (strict):** `{BASE_URL}/auth/callback`, e.g. `https://ipa.example.com/auth/callback`.
   - Scopes: `openid`, `email`, `profile`, plus a scope mapping that exposes groups. Authentik's default `profile` scope does **not** include `groups` as a claim in all versions: create **Customization → Property Mappings → Scope Mapping** named `groups` with scope name `groups` and expression `return {"groups": [g.name for g in request.user.ak_groups.all()]}`, then add it to the provider's selected scopes.
   - Issuer is `https://auth.example.com/application/o/<app-slug>/` → `OIDC_ISSUER` (with trailing slash).
4. Put into `docker/.env`: `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET`, `OIDC_SCOPES=openid email profile groups`, `OIDC_ROLE_CLAIM=groups`, `OIDC_ADMIN_VALUE=ipa-store-admins`.
5. Keycloak works too: add a groups mapper (token claim `groups`) and set the same variables.

## 2. Signing material (Apple Developer Portal)
1. Portal → Certificates → create/download an **Apple Distribution** certificate; export it with its private key from Keychain Access as **`dist.p12`** (set a password → `P12_PASSWORD`).
2. Create an **App ID** wildcard (or per-app) and an **Ad Hoc** provisioning profile containing that certificate and your devices; download as **`adhoc.mobileprovision`**. See `apple-portal-steps.md`.
3. Place both in a directory **outside the repo** (e.g. `/srv/ipa-store/certs`, `chmod 700`) and set `CERTS_DIR` to it. Compose mounts it read-only at `/certs`; `P12_PATH`/`PROV_PATH` default to `/certs/dist.p12` and `/certs/adhoc.mobileprovision`. Never commit these files.

## 3. Per approval batch (repeat every time devices are approved)
1. Admin approves devices in the UI (a re-sign job starts, but it uses the *old* profile — it's not useful yet).
2. Download `apple-devices.txt` (Admin → Devices → export).
3. Import into the Apple portal (`apple-portal-steps.md` §A).
4. Regenerate/download the Ad Hoc profile (§B).
5. Replace the file at `$CERTS_DIR/adhoc.mobileprovision` (same filename).
6. Click **Re-sign all apps** (or `POST /api/admin/resign-all`). Wait for the job to succeed.
7. Tell the new user to reinstall apps.

## 4. Real-device test (iPhone)
1. Open `https://<domain>/register` in **Safari**, log in, tap register → allow profile download.
2. Settings → **Profile Downloaded** → Install. Safari returns to the store (pending status). Confirm the device shows as pending in Admin → Devices.
3. Approve, run the batch loop above.
4. On the iPhone open an app's install page and tap **Install**. If prompted, Settings → General → VPN & Device Management → trust the developer certificate. Confirm the app launches.
5. Remove the registration profile afterwards if desired (Settings → General → VPN & Device Management).

## 5. HTTPS
Point DNS at the server, open 80/443, set `SITE_ADDRESS`/`BASE_URL`, start Caddy, and verify renewal — see `https.md`.

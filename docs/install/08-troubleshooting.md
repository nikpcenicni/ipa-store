# 7. Troubleshooting

Start with the logs: `docker compose logs --tail=200 backend caddy`, or `kubectl -n ipa-store logs deploy/ipa-store-backend`. Job output is under **Admin → Jobs** (expand a job), and who did what is under **Admin → Audit**.

## Enrollment

### “Profile installation failed” / “The certificate for this server is invalid”
The phone does not trust the TLS certificate of `BASE_URL`. Use a publicly trusted certificate (Let's Encrypt). Self-signed and private-CA certificates do not work. Check with `curl -v https://ipa.example.com/healthz` from outside your network.

### Profile installs, then Safari shows an error, or the device never appears as pending
- The callback must reach `POST /register/udid` on `BASE_URL`. `BASE_URL` must be the public URL, not `localhost` or an internal name.
- `400 invalid or expired token`: the profile is older than `REG_TOKEN_TTL` (15 min), or was already used by a *different* device. Download it again. Tapping **Install** a second time on the same phone is fine: the store answers the repeat with the first result.
- Once the device shows as pending, the profile has done its job: remove it in Settings → General → VPN & Device Management.
- `400` with a parse error: something between the phone and the backend changed the body (e.g. a WAF). The body is a signed (PKCS#7) plist and must pass through untouched.

### A device shows “Not verified”
An iPhone signs its enrollment answer with a certificate Apple built into it. *Not verified* means that signature was missing or wrong, so someone could have typed in the UDID. The backend log says why, on a line with `enrollment answer`:
- `none readable`: the body was not signed at all, or something between the phone and the backend changed it.
- `certificates issued by: ['…']` naming an Apple CA other than *Apple iPhone Device CA*: a genuine device whose CA the store does not know. Please [report it](https://github.com/nikpcenicni/ipa-store/issues) with that line (it contains no UDID).
- `for another registration token`: an answer recorded from an earlier enrollment.

Compare the UDID with the one the owner reads from their phone (connected to a Mac, in Finder), then approve or reject as usual. When your own devices enroll as verified, set `ENROLL_REQUIRE_SIGNATURE=1` (Helm `config.enrollRequireSignature: true`) to refuse everything else. Devices that were imported or enrolled before 0.6 show no mark.

### “Register this device” downloads nothing
It must be opened in **Safari** on the phone. Chrome, Firefox and in-app browsers (Gmail, Slack, ...) cannot hand profiles to Settings.

## Login

### Redirect loop, or 401 right after logging in
- `BASE_URL` is https but you are browsing over http (or the reverse): the session cookie is `Secure` when `BASE_URL` is https.
- Behind another proxy: it must send `X-Forwarded-Proto: https` and `Host`. The backend trusts forwarded headers from its proxy.
- Server clock far off: check `timedatectl`. ID-token validation is time-sensitive.

### Logging in or registering shows “too many requests” (429)
More than `RATE_LIMIT_PER_MINUTE` (30) requests to `/auth/*` and `/register/*` came from one address in a minute. Behind a tunnel or CDN all users share one address: raise the limit ([07](07-operations.md#rate-limiting)).

### IdP says “redirect_uri mismatch” / “Invalid redirect uri”
Register exactly `https://<store-domain>/auth/callback` (scheme, host, no trailing slash).

### Logging out shows “Invalid redirect uri” or an IdP error page
The store sends the browser to the IdP's end-session endpoint with `post_logout_redirect_uri=https://<store-domain>/`
(RP-initiated logout). Register exactly that URI, with the trailing slash, as a post-logout redirect URI
([Authentik](03-oidc-authentik.md#33-create-the-provider-and-application), [Keycloak](03-oidc-keycloak.md#32-client)),
or set `OIDC_RP_LOGOUT=0` to end only the store's session.

### `/auth/login` returns 503
OIDC is not configured: `OIDC_ISSUER`, `OIDC_CLIENT_ID` or `OIDC_CLIENT_SECRET` is empty.

### Admin pages say “Not authorized”
The ID token or userinfo lacks the admin value in `OIDC_ROLE_CLAIM`.
- Authentik: Provider → **Preview** for your user ([03-oidc-authentik.md §3.4](03-oidc-authentik.md#34-make-sure-the-groups-claim-is-sent)).
- Keycloak: Client scopes → **Evaluate** ([03-oidc-keycloak.md §3.3](03-oidc-keycloak.md#33-groups-claim)). “Full group path” must be **off**.
- Admin status is evaluated at login: log out and in again after changing groups.

## Signing

| Job error | Cause | Fix |
|---|---|---|
| `P12_PATH not found` / `PROV_PATH not found` | file missing at the path inside the container | Compose: check `CERTS_DIR` and file names; Helm: `certs.p12Key` / `provisioningProfileKey` |
| `Permission denied` | uid 10001 cannot read the files | `chown 10001:10001`, `chmod 0400` ([02 §2.6](02-apple-signing.md#26-put-the-files-on-the-server)) |
| zsign cannot open the p12 / wrong password | `P12_PASSWORD` wrong, a p12 exported with legacy ciphers that OpenSSL 3 refuses, or `ZSIGN_BIN` is a stock zsign, which ignores the password the store passes in `ZSIGN_P12_PASSWORD` | Re-export with modern ciphers (below); use the zsign in the backend image, or build yours with the patches in `backend/zsign/` |
| `zsign: not found` | image built without zsign, or `ZSIGN_BIN` points elsewhere | `docker compose exec backend zsign -v`; rebuild the image |
| timeout | very large IPA | signing is limited to 10 min per app |

Re-export a legacy `.p12` (e.g. from an old Keychain) so OpenSSL 3 can read it:
```bash
openssl pkcs12 -legacy -in dist.p12 -nodes -out /dev/shm/dist.pem      # asks for the old password
openssl pkcs12 -export -in /dev/shm/dist.pem -out dist-new.p12          # asks for the new password
shred -u /dev/shm/dist.pem
```

## Installing

### There is no Install button, only “Register this device” or “Waiting for approval”
The account has no **approved** device. Register the phone, or have an admin approve it. If the phone is already approved, it belongs to another account or to none: check its owner in **Admin → Devices** and use **Assign**. Admins need an approved device too (the API answers `409 no approved device`).

### Unable to install “App”
Check, in order:
1. The device is **approved**, **and** imported into the Apple portal, **and** the Ad Hoc profile was regenerated with it selected.
2. The new profile replaced the file on the server (Kubernetes: wait for the Secret to sync), **and** *Re-sign all apps* ran **after** that and succeeded.
3. The profile and certificate have not expired.
4. The app's minimum iOS version is not newer than the phone's.
5. Device logs, for the exact reason: Mac → Console.app → select the phone → filter `installd` while tapping Install.

### The install sits on “Waiting…” or “Installing…” forever
- **The app keeps an App Store bundle ID** (tweaked apps such as YouTube builds keep `com.google.ios.youtube`) and the official app is installed or offloaded. iOS treats the build as an update to it. Delete the official app (Settings → General → iPhone Storage → the app → **Delete App**, not *Offload App*), then install again. Admins: set **App Store conflict** on the app's page (Admin → Sources → the app) so its install page warns users first. Or set **Bundle ID override** on the same page to sign the build under its own ID, so it installs next to the official app (Google sign-in, keychain sharing, push, App Groups and universal links may then stop working).
- A stuck install blocks every install after it, so other apps then hang too. Touch and hold the stuck icon → **Cancel Download**, restart the phone, then install again.

### The store shows the wrong apps as installed
It goes by what it delivered, so it doesn't notice a deleted app or one installed another way. Correct it in the iPhone and iPad app, under **On this device** on the app's page or **Updates → Mark Installed Apps**, or use [app sync](11-app-sync.md), which reads it from the device. If an install was not recorded at all, the store could not tell which device it was for: the backend log says `install of version … not recorded`. Choose the device under **This device** on the install page.

### Installed the new build but nothing changed
Installing over a copy that was signed differently (after **Re-sign all apps**, a new profile or new entitlements) can leave the old binary in place, and the app keeps failing the same way. Delete the app, then install again. The install page shows when the build was last signed, and tells a user who installed the same version from that phone before the re-sign to delete it first.

### Tapping Install does nothing
Use Safari on the phone. Install links expire after `INSTALL_TOKEN_TTL` (1 h): reload the page. The site must be https with a valid certificate.

### App installs but crashes on launch
- The IPA is still App Store-encrypted (FairPlay). Only decrypted IPAs can be re-signed, and only distribute what you have the rights to ([ip-responsibility.md](../ip-responsibility.md)).
- The app needs entitlements a wildcard App ID cannot provide (App Groups, iCloud, Push) ([02 §2.3](02-apple-signing.md#23-create-an-app-id)).
- Extensions (widgets, share, Safari, notifications) don't load: check the sign job's log. Each extension should have an `entitlements for PlugIns/…: application-identifier=TEAM.<its bundle id>` line. `zsign did not apply per-bundle entitlements` means `ZSIGN_BIN` is a stock zsign; use the backend image's (it carries the patch in `backend/zsign/`).

## App Store Connect automation

| Symptom | Fix |
|---|---|
| Panel says *not configured* | Read the listed issues: `ASC_KEY_ID` empty, `ASC_KEY_PATH` missing or unreadable by uid 10001 |
| `-> 401` in the job error | Wrong `ASC_KEY_ID` / `ASC_ISSUER_ID` (a team key needs the issuer; an individual key must have it empty), revoked key, or server clock off by minutes |
| `-> 403` | The key's access level is too low: use an Admin key |
| `App ID with bundle identifier '*' not found` | Create the wildcard App ID once ([02 §2.3](02-apple-signing.md#23-create-an-app-id)) or set `ASC_BUNDLE_ID` to the identifier you created |
| `the store has no .p12 yet …` | The team's certificates were made elsewhere (e.g. by Xcode) and their private keys are not in the store. Click **Generate distribution certificate**; don't set `ASC_CERTIFICATE_ID` to one of them |
| `several distribution certificates; set ASC_CERTIFICATE_ID` | Only shown when a `.p12` is present (`P12_PATH`): pick the ID matching it from the error, or generate a new certificate in the panel |
| `no valid distribution certificate` | Click **Generate distribution certificate** |
| Certificate generation `-> 409` about the maximum number of certificates | Revoke an unused distribution certificate in the portal and retry |
| `maximum number of devices` | Apple's yearly limit is reached; slots free up only at membership renewal |
| `no approved devices` | An Ad Hoc profile needs at least one device: approve one first |
| Sync succeeded but installs still fail | Check that the `resign_all` job after it succeeded; the job log shows `-m /data/signing/adhoc.mobileprovision` |

## Sources

| Symptom | Fix |
|---|---|
| `400 host not allowed: <host>` | Add the host to `SOURCE_ALLOWED_HOSTS` and restart the backend. Redirect targets count too: GitHub release downloads redirect to `objects.githubusercontent.com` or `release-assets.githubusercontent.com`. |
| `502` on sync | Source unreachable or not valid AltStore JSON: `curl -s <url> \| python3 -m json.tool \| head` |
| Sync says not modified, but the source changed | The server returned `304` for the stored ETag, or the body hash is unchanged. Delete and re-add the source to reset. |
| A version fails with `release asset is <x>, linked app is <y>` | The IPA in the GitHub release has another bundle ID than the app the repository feeds. Nothing was changed; check the asset pattern, or that it is the right repository. |
| An uploaded app is no longer under *Manual uploads* | A source feeds it now, and it is listed there ([07](07-operations.md#uploads-and-sources)). |
| Unpublish returns `409 a job is signing it` | A sign or re-sign job is running. Try again when it has finished (**Admin → Jobs**). |
| A version fails with `same IPA as version …` | Another source already has that release (same file, or same version and build). Nothing to do. |
| New versions are not picked up by themselves | `SOURCE_SYNC_HOURS` is `0`, or a job is running (the round is retried 10 minutes later). The source's page shows the last and next automatic sync. |
| *Publish them once signed* is on, but the version is only signed | An admin published a newer version in the meantime; the job log and a notification say so. |
| Upload fails with `413` | Larger than 4 GiB, or a proxy limit: Caddy `request_body max_size`, ingress-nginx `proxy-body-size` |

## Devices

| Symptom | Fix |
|---|---|
| Approve returns `409 device limit reached` | Approved + disabled = `DEVICE_LIMIT`. Free slots only at Apple membership renewal ([07](07-operations.md#device-quota)). |
| Apple import says some devices are invalid | Already registered UDIDs are skipped, which is fine. Run `scripts/validate-udid-csv.py` on the file. |
| Registering shows *“belongs to another account”* | The UDID is already linked or assigned to someone else. Check **Admin → Devices** and use **Assign** to move it ([07](07-operations.md#device-ownership)). |
| Imported device stays *Unassigned* after its owner logged in | The assignment email must match the email the IdP sends, ignoring case. Reassign with the right email, or have the owner register the phone. |
| *Import existing devices* skips rows as `invalid UDID` | UDIDs are 40 hex characters or `XXXXXXXX-XXXXXXXXXXXXXXXX`, first column. Check for a missing tab or comma. |
| *Import from Apple* returns 409 | App Store Connect automation is off (`ASC_ENABLED`). Use **Import file** instead. |

## Infrastructure

| Symptom | Fix |
|---|---|
| Caddy: `challenge failed` | DNS not pointing at the host, or port 80 closed |
| `/metrics` returns 403 | Caddy only serves it to private addresses; scrape from inside the network, or set `METRICS_TOKEN` and use the backend directly |
| Backend exits: `SESSION_SECRET is required` | Set it in `.env` or the Secret |
| Helm: `baseUrl must start with https://` | Intentional; iOS requires TLS |
| Kubernetes: new profile not picked up | Wait 1–2 min after `kubectl apply`; check `sha256sum /certs/adhoc.mobileprovision` in the pod. A `subPath` mount would never update, which is why the chart does not use one. |
| Kubernetes: PVC `Pending` | No default StorageClass: set `persistence.*.storageClass` |

## iPhone and iPad app, app sync
See the tables at the end of [10-ios-app.md](10-ios-app.md#troubleshooting) and [11-app-sync.md](11-app-sync.md#troubleshooting).

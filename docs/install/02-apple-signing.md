# 2. Apple signing material

Two ways to manage signing material:

| | Manual (default) | Automated (`ASC_ENABLED=1`) |
|---|---|---|
| Device registration, profile regeneration | you, in the portal, after every approval batch | the store, through the App Store Connect API, right after each approval |
| Distribution certificate | you create it and export `dist.p12` (§2.1–2.2) | the store can generate it on request (key never leaves the `.p12`) |
| What you provide | `dist.p12`, `adhoc.mobileprovision`, password | an API key (`.p8`), the password, and a wildcard App ID (§2.3) |

Both need §2.3 (App ID). The manual steps (§2.1–2.6) are below; for automation, do §2.3 and then jump to [§2.7](#27-optional-automate-with-the-app-store-connect-api).

With the manual path you will end up with two files and one password:

| File | Purpose | Env var |
|---|---|---|
| `dist.p12` | Apple **Distribution** certificate and its private key | `P12_PATH` (path only) |
| `adhoc.mobileprovision` | **Ad Hoc** provisioning profile: the certificate, the App ID and the list of devices | `PROV_PATH` (path only) |
| password of `dist.p12` | lets zsign open the `.p12` | `P12_PASSWORD` |

> These files never go into the git repository, a Docker image or a Helm values file. The store application only passes their **paths** to `zsign` and never reads them itself.

## 2.1 Create the Distribution certificate

You need a certificate signing request (CSR). Use either path below.

### Option A: macOS Keychain Access
1. Keychain Access → menu **Keychain Access → Certificate Assistant → Request a Certificate From a Certificate Authority…**
2. Enter your email and a common name, choose **Saved to disk**, and save `CertificateSigningRequest.certSigningRequest`.
3. Continue with [2.2](#22-upload-the-csr).
4. After downloading `distribution.cer`, double-click it to add it to the login keychain.
5. In **My Certificates**, expand **Apple Distribution: <Your Name> (TEAMID)**, select both the certificate and its private key, right-click → **Export 2 items…** → format **Personal Information Exchange (.p12)** → save as `dist.p12` → set a strong password (this is `P12_PASSWORD`).

### Option B: OpenSSL (Linux, no Mac needed)
```bash
mkdir -p ~/ipa-signing && cd ~/ipa-signing && umask 077
openssl genrsa -out dist.key 2048
openssl req -new -key dist.key -out dist.csr \
  -subj "/emailAddress=you@example.com/CN=Your Name/C=US"
```
Continue with [2.2](#22-upload-the-csr), then convert the downloaded certificate:
```bash
openssl x509 -inform DER -in distribution.cer -out dist.pem
openssl pkcs12 -export -inkey dist.key -in dist.pem -out dist.p12   # prompts for the export password = P12_PASSWORD
shred -u dist.key   # once dist.p12 is safely stored, if you don't want a loose key file around
```

## 2.2 Upload the CSR
1. <https://developer.apple.com/account> → **Certificates, Identifiers & Profiles** → **Certificates** → **+**.
2. Choose **Apple Distribution** → **Continue**.
3. Upload the CSR → **Continue** → **Download** (`distribution.cer`).

The certificate is valid for **1 year**. Put a reminder in your calendar (see [07-operations.md](07-operations.md#yearly-renewals)).

## 2.3 Create an App ID
One **wildcard** App ID lets a single Ad Hoc profile sign every app, whatever its bundle identifier.

1. **Identifiers** → **+** → **App IDs** → **App** → **Continue**.
2. Description `ipa-store wildcard`, Bundle ID **Wildcard**, value `*` (or `com.example.*` to limit it).
3. **Continue** → **Register**.

> **Wildcard limitation:** wildcard App IDs cannot carry capabilities such as Push Notifications, iCloud, App Groups or Sign in with Apple. The store removes those entitlements when it signs (set `SIGNING_TEAM_ID`, see [2.6](#26-put-the-files-on-the-server)), so apps install and launch, but those features will not work. App extensions are signed with entitlements built from their own binary and bundle ID, with the same limits. If one app needs those capabilities, create an explicit App ID and a separate Ad Hoc profile for it. The store currently uses one profile for everything (see [ROADMAP](../../ROADMAP.md)).

## 2.4 Register at least one device
An Ad Hoc profile must contain at least one device. If you don't have a UDID yet, install the store first and register your own phone through it ([06-first-run.md](06-first-run.md)). Then come back here and import the device list it exports ([apple-portal-steps.md](../apple-portal-steps.md#a-register-new-devices)).

To bootstrap with a phone you have at hand, connect it to a Mac: Finder → select the phone → click the serial number line until it shows the UDID → right-click → Copy. Then **Devices** → **+** → enter it.

## 2.5 Create the Ad Hoc profile
1. **Profiles** → **+** → under *Distribution* choose **Ad Hoc** → **Continue**.
2. App ID: the wildcard from 2.3 → **Continue**.
3. Certificate: the Apple Distribution certificate from 2.2 → **Continue**.
4. Devices: **Select All** → **Continue**.
5. Name: `ipa-store adhoc` → **Generate** → **Download**. Rename the file to `adhoc.mobileprovision`.

The profile expires after **1 year** or when the certificate expires, whichever comes first. **Every time you add devices you must edit, re-download and replace it, then re-sign all apps.**

## 2.6 Put the files on the server
Docker Compose host (the backend container runs as uid **10001**):
```bash
sudo install -d -m 0700 -o 10001 -g 10001 /srv/ipa-store/certs
sudo install -m 0400 -o 10001 -g 10001 dist.p12               /srv/ipa-store/certs/dist.p12
sudo install -m 0400 -o 10001 -g 10001 adhoc.mobileprovision  /srv/ipa-store/certs/adhoc.mobileprovision
```
Kubernetes: create a Secret instead. See [05-kubernetes.md](05-kubernetes.md#3-create-the-secrets).

Also note your **Team ID** (developer.apple.com → **Membership details**, 10 characters) and set it as `SIGNING_TEAM_ID` (Helm: `config.signingTeamId`). The store needs it to give each app its own `application-identifier`; without it a wildcard profile's `TEAMID.*` is copied into the app, which then installs but does not launch.

Keep an offline backup of `dist.p12` and its password (a password manager is fine). If you lose the private key you must revoke the certificate and create a new one, then regenerate the profile.

## 2.7 Optional: automate with the App Store Connect API
The store talks to Apple's **official** App Store Connect API with an API key. It never logs in to the portal as you, and never scrapes or browser-automates it. It is off unless `ASC_ENABLED=1`.

What it does:
- **After each approval** (or **Sync with Apple now**): registers new devices in your team, re-enables approved ones Apple has disabled, disables in Apple those you disabled, creates a fresh Ad Hoc profile for all approved devices, writes it to `/data/signing/adhoc.mobileprovision`, deletes the previous profile **it** created, and then re-signs every published app.
- **Generate distribution certificate** (button, never automatic): creates a private key and CSR inside the backend, has Apple issue an Apple Distribution certificate, and stores both in `/data/signing/dist.p12`, encrypted with `P12_PASSWORD`. Then it syncs and re-signs.
- When a managed file exists in `/data/signing`, it is used instead of `P12_PATH` / `PROV_PATH`.

It never deletes devices, profiles it didn't create, or certificates. Apple's yearly device limit still applies.

### Create the API key
1. <https://appstoreconnect.apple.com> → **Users and Access** → **Integrations** → **App Store Connect API**.
2. **Team Keys** → **Generate API Key** (the first time, request access as Account Holder). Name it `ipa-store`, access **Admin** (creating certificates and profiles needs admin-level access).
   An **Individual Key** also works; then leave `ASC_ISSUER_ID` empty.
3. Note the **Key ID** and, for team keys, the **Issuer ID** shown above the table.
4. **Download API Key** → `AuthKey_<KEYID>.p8`. Apple lets you download it **once**; keep a copy in your password manager.
5. Treat the key like the `.p12`: it can create certificates for your team. Revoke it in the same screen if it leaks.

### Install it
Docker Compose:
```bash
sudo install -m 0400 -o 10001 -g 10001 AuthKey_ABC123DEFG.p8 /srv/ipa-store/certs/AuthKey.p8
```
`docker/.env`:
```bash
ASC_ENABLED=1
ASC_KEY_ID=ABC123DEFG
ASC_ISSUER_ID=69a6de70-xxxx-xxxx-xxxx-5b8c7c11a4d1   # empty for an individual key
ASC_KEY_PATH=/certs/AuthKey.p8
ASC_BUNDLE_ID=*                                        # your wildcard App ID from §2.3
P12_PASSWORD=<strong password>                         # protects a generated dist.p12
```
Then `docker compose up -d`.

Kubernetes: add the key to the certs Secret (`--from-file=AuthKey.p8=./AuthKey_ABC123DEFG.p8`) and set `config.asc.enabled: true`, `config.asc.keyId`, `config.asc.issuerId`. See [05-kubernetes.md](05-kubernetes.md#optional-app-store-connect-automation).

### Choose the certificate
| Situation | Do |
|---|---|
| No distribution certificate yet | Admin → Devices → **Generate distribution certificate**. No `dist.p12` needed beforehand. |
| You already sign with your own `dist.p12`, and the team has exactly one distribution certificate | Nothing; it is picked automatically. |
| Several distribution certificates exist | Set `ASC_CERTIFICATE_ID` to the one matching your `dist.p12`. The sync error lists the IDs, serials and expiry dates. |

Apple limits how many distribution certificates a team can hold (typically 2–3). The store does not revoke old ones: do that in the portal.

### Check it
Admin → Devices shows an **Apple Developer** panel. It should say **automatic** with no warnings. Click **Sync with Apple now** (you need at least one approved device): the job log lists registered devices and the new profile, followed by a `resign_all` job.

Next: identity provider, [Authentik](03-oidc-authentik.md) or [Keycloak](03-oidc-keycloak.md)

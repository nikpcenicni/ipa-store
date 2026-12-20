# 2. Apple signing material

You will end up with two files and one password:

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

> **Wildcard limitation:** wildcard App IDs cannot carry capabilities such as Push Notifications, iCloud, App Groups or Sign in with Apple. Apps that depend on them install and launch, but those features will not work. If one app needs them, create an explicit App ID and a separate Ad Hoc profile for it. The store currently uses one profile for everything (see [ROADMAP](../../ROADMAP.md)).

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

Keep an offline backup of `dist.p12` and its password (a password manager is fine). If you lose the private key you must revoke the certificate and create a new one, then regenerate the profile.

Next: identity provider, [Authentik](03-oidc-authentik.md) or [Keycloak](03-oidc-keycloak.md)

# 5. First run

This walks through the complete loop once: admin login → register a phone → Apple portal → sign → install.

## 5.1 Log in as admin
Open `https://ipa.example.com/` → you are redirected to your IdP → log in with a user in `ipa-store-admins`. The top bar should show **Devices** and **Sources**. If it doesn't, see [troubleshooting](08-troubleshooting.md#admin-pages-say-not-authorized).

## 5.2 Register your iPhone
On the iPhone, **in Safari** (not Chrome or an in-app browser):
1. Open `https://ipa.example.com/register` and log in.
2. Tap **Register this device** → *“This website is trying to download a configuration profile”* → **Allow**.
3. Open **Settings** → **Profile Downloaded** (near the top) → **Install** → enter the passcode → **Install**.
   iOS shows the profile as *Not Verified*. That is expected: the profile only asks the phone to report its UDID, model and iOS version once. It installs nothing that stays on the device.
4. iOS hands back to Safari at `/register?status=pending`, with *“Device submitted, awaiting admin approval”*.

The enrollment token in the profile is single-use and expires after 15 minutes (`REG_TOKEN_TTL`). If step 3 happens later than that, download the profile again.

## 5.3 Approve it
Desktop, **Admin → Devices**:
1. The phone is listed as **pending** with your email, model and UDID → **Approve**.
2. The quota bar counts it. A `resign_all` job starts automatically, but it still uses the **old** profile, so it is not useful yet. The banner reminds you of the next steps.

## 5.4 Apple Developer Portal
**With App Store Connect automation** ([02 §2.7](02-apple-signing.md#27-optional-automate-with-the-app-store-connect-api)) this step is automatic: the approval queued an `apple_sync` job that registers the device, regenerates the profile, and is followed by `resign_all`. Wait until both show **succeeded** under *Recent jobs*, then go to 5.5. If you have no distribution certificate yet, click **Generate distribution certificate** first.

**Manual:**
1. **Admin → Devices → Download Apple import file** (`apple-devices.txt`).
   Optional check: `python3 scripts/validate-udid-csv.py apple-devices.txt`.
2. Import it and regenerate the Ad Hoc profile: [apple-portal-steps.md](../apple-portal-steps.md) §A and §B.
3. Replace the profile on the server:
   - Compose: `sudo install -m 0400 -o 10001 -g 10001 ~/Downloads/new.mobileprovision /srv/ipa-store/certs/adhoc.mobileprovision`
   - Kubernetes: [05-kubernetes.md › Replacing the profile](05-kubernetes.md#replacing-the-profile-after-approving-devices)
4. **Admin → Devices → Re-sign all apps** → wait for the job to show **succeeded**.

## 5.5 Add an app
Read [ip-responsibility.md](../ip-responsibility.md) first: only distribute apps you have the rights to.

**Upload:** **Admin → Sources → Upload IPA** → pick a decrypted `.ipa` → it appears under *Versions → new*.

**Or subscribe to an AltStore-format source:** add every host it uses to `SOURCE_ALLOWED_HOSTS` (restart the backend), then **Add source** → name + URL → **Sync now**. New versions appear under *Versions → new*.

Then, for the version:
1. **Sign** → a `sign` job runs (seconds to a minute) → status **signed**.
2. **Publish** → status **published**; any previously published version of the same app becomes **superseded**.

## 5.6 Install on the phone
In Safari on the registered phone: **Apps** → pick the app → **Install** → confirm *“ipa.example.com would like to install …”*. The icon appears on the home screen and fills in as it downloads.

Ad Hoc apps need **no** “trust developer” step and no Developer Mode. If the install fails, see [troubleshooting](08-troubleshooting.md#unable-to-install-app).

## 5.7 Optional: remove the enrollment profile
It was already removed automatically after reporting. If you still see one under **Settings → General → VPN & Device Management**, you can delete it safely.

## 5.8 Devices already registered with Apple
If your Apple Developer account already lists devices (registered by hand, through Xcode, or by another tool), bring them into the store instead of re-registering them. Manual mode assumes the profile at `PROV_PATH` already includes them: if you are not sure, regenerate it in the portal after importing (5.4 steps 2–4). With App Store Connect automation the store regenerates it for you.

1. **Admin → Devices → Import existing devices**, then either:
   - **Import from Apple** (only with App Store Connect automation): every iOS device of the team is imported. *Enabled* devices become **approved**, *disabled* ones **disabled**.
   - **Import file**: a tab- or comma-separated file with the UDID first, then the name and, optionally, the platform. A header row (`Device ID` or `UDID`) is allowed, so the store's own `apple-devices.txt` works. Without automation, copy the UDIDs and names from **Certificates, IDs & Profiles → Devices** in the portal. Non-iOS rows, malformed UDIDs and UDIDs already in the store are skipped and listed.
2. Imported devices are **approved** but **unassigned**. Link each one to its owner in one of two ways:
   - **The owner registers the phone** (5.2). Because the UDID is already known, it is linked to their account immediately and they see *“now linked to your account”*. No approval and no re-sign is needed.
   - **Admin → Devices → Assign** with the owner's email. If they have logged in before, the device is linked now; otherwise it is linked the first time someone logs in with that email.
3. If someone registers a phone that is already linked to (or assigned to) another account, nothing changes, they see a warning, and admins are notified. Use **Assign** to move it.

Imported devices count toward the device quota like any other (Apple already counts them), but the quota never blocks an import. When an import adds approved devices and apps are already published, the usual follow-up runs: `apple_sync` with automation, otherwise `resign_all`.

## The loop from now on
| Event | You do |
|---|---|
| New user | They log in and register their phone (5.2). You approve; run 5.4 (automatic with App Store Connect automation). |
| Phone already in the Apple account | Import it, then assign it or let the owner register it (5.8). No portal steps |
| New app or version | Upload or sync → Sign → Publish |
| Profile renewed (yearly) | Replace the file → Re-sign all apps |

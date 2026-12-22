# 5. First run

This walks through the complete loop once: admin login → register a phone → Apple portal → sign → install.

## 5.1 Log in as admin
Open `https://ipa.example.com/` → you are redirected to your IdP → log in with a user in `ipa-store-admins`. The sidebar (a bar along the top on a phone) should show an **Admin** section with **People**, **Devices**, **Sources**, **Reports**, **Jobs** and **Audit**. If it doesn't, see [troubleshooting](08-troubleshooting.md#admin-pages-say-not-authorized).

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
   *Not verified* next to it means the store could not confirm that the phone itself sent the UDID ([troubleshooting](08-troubleshooting.md#a-device-shows-not-verified)). Compare it with the owner's before you approve.
2. The quota bar counts it. A `resign_all` job starts automatically, but it still uses the **old** profile, so it is not useful yet. The banner reminds you of the next steps.

## 5.4 Apple Developer Portal
**With App Store Connect automation** ([02 §2.7](02-apple-signing.md#27-optional-automate-with-the-app-store-connect-api)) this step is automatic: the approval queued an `apple_sync` job that registers the device, regenerates the profile, and is followed by `resign_all`. Wait until both show **succeeded** under **Admin → Jobs**, then go to 5.5. If you have no distribution certificate yet, click **Generate distribution certificate** first.

**Manual:**
1. **Admin → Devices → Download Apple import file** (`apple-devices.txt`).
   Optional check: `python3 scripts/validate-udid-csv.py apple-devices.txt`.
2. Import it and regenerate the Ad Hoc profile: [apple-portal-steps.md](../apple-portal-steps.md) §A and §B.
3. Replace the profile on the server:
   - Compose: `sudo install -m 0400 -o 10001 -g 10001 ~/Downloads/new.mobileprovision /srv/ipa-store/certs/adhoc.mobileprovision`
   - Kubernetes: [05-kubernetes.md › Replacing the profile](05-kubernetes.md#replacing-the-profile-after-approving-devices)
4. **Admin → Sources → Re-sign all apps** → wait for the job to show **succeeded** under **Admin → Jobs**.
5. Enter the certificate's and profile's expiry dates under **Admin → Devices → Certificate and profile expiry**, so the store can [warn you in time](07-operations.md#expiry-warnings).

## 5.5 Add an app
Read [ip-responsibility.md](../ip-responsibility.md) first: only distribute apps you have the rights to.

Sources work like folders: **Admin → Sources** lists them, a source opens to its apps, and an app opens to its details and **Version history** (every version, highest version number first). Add apps in any of these ways:

- **Upload:** **Admin → Sources → Upload .ipa** → pick a decrypted `.ipa` → it appears under **Manual uploads**.
- **AltStore-format source:** add every host it uses to `SOURCE_ALLOWED_HOSTS` (restart the backend), then **Add source → AltStore source** → URL → **Add**. The source is synced once straight away, and then every `SOURCE_SYNC_HOURS` (6 by default; Helm `config.sourceSyncHours`); open it and click **Sync now** to check sooner.
- **GitHub releases** (an app published as a release asset, with no AltStore source): add `api.github.com,github.com,objects.githubusercontent.com,release-assets.githubusercontent.com` to `SOURCE_ALLOWED_HOSTS`, then **Add source → GitHub releases** → `owner/repo` → **Check** to see which releases have an `.ipa` → **Add**. Every release with a file matching the asset pattern (default `*.ipa`) becomes a version and its release notes become *What's new*. The app's name and bundle ID are read from the IPA when it is first signed. Optionally set `GITHUB_TOKEN` (public repositories only) to raise GitHub's limit of 60 API requests an hour.
- **Link a GitHub repository to an uploaded app** (you uploaded an app by hand and its developer publishes releases on GitHub): with the same `SOURCE_ALLOWED_HOSTS` as above, open the app (**Manual uploads** → the app) → **Updates → Link GitHub repo** → `owner/repo`, asset pattern, pre-releases → **Check** (the newest matching releases are listed, with a warning when the newest is not newer than the app's newest version) → **Link**. The repository then appears as a GitHub source and its releases become new versions of that app; the versions you uploaded stay. Each release's IPA must have the app's bundle ID: one that does not is marked **failed** when you sign it (`release asset is <x>, linked app is <y>`, also sent as a notification) and the app is not changed. A release identical to a version you uploaded is not signed twice: the uploaded version moves to the source, keeps working and stays marked **Uploaded**. An app has one updating source, so an app fed by an AltStore source or already linked cannot be linked. Once a source feeds an app, the app is listed under that source and no longer under **Manual uploads**, and the source's automation applies to its new versions. Deleting the source unlinks it: the app and all its versions stay, listed under **Manual uploads** again.

Then, for the app (the button only ever acts on its newest version):
1. **Sign** → a `sign` job runs (seconds to a minute) → status **signed**.
2. **Publish** → status **published**; any previously published version of the same app becomes **superseded**.

**Taking a version back:** open the app's **Version history → Unpublish**, for the live version or an old one. Its install links stop working and the signed file is deleted; copies on devices stay. If it was the live one, the app leaves the store. To go back to an older version, unpublish it, **Sign** it again and **Publish** it.

To skip these clicks for a source you trust, open it and tick **Sign new versions automatically** (and **Publish them once signed**), or tick them in **Add source**. After each sync, manual or automatic, the newest new version of each of its apps is signed (and published, superseding the previous one). Older versions that show up later are left alone, and you are notified of each step if notifications are set up.

If the build keeps the bundle ID of an App Store app, the two can't be installed side by side. On the app's page either name that app under **App Store conflict** (users are told to delete it first), or set a **Bundle ID override** to sign the build under its own ID; see [troubleshooting](08-troubleshooting.md#the-install-sits-on-waiting-or-installing-forever). An override applies at the next sign: the page offers **Re-sign now** while a signed version still has the old ID.

An app without an icon from its source gets the one inside the IPA when it is uploaded or signed.

## 5.6 Install on the phone
In Safari on the registered phone: **Apps** → pick the app → **Install** → confirm *“ipa.example.com would like to install …”*. **Install** only shows once you have an approved device; before that the page offers **Register this device** or says it is waiting for approval. The icon appears on the home screen and fills in as it downloads.

Ad Hoc apps need **no** “trust developer” step and no Developer Mode. If the install fails, see [troubleshooting](08-troubleshooting.md#unable-to-install-app).

The store remembers which version each device got from it, so **Apps** can show only what is installed, with updates first, and an app's admin page shows on how many devices it is. If you have several devices, the install page says which one it thinks you are on; use **Change** if it is wrong.

Two optional additions: the [iPhone and iPad app](10-ios-app.md), and [app sync](11-app-sync.md), which lets the device itself report what is installed.

## 5.7 Optional: remove the enrollment profile
It was already removed automatically after reporting. (The [app sync](11-app-sync.md) profile is another one, and has to stay for app sync to work.) If you still see the enrollment profile under **Settings → General → VPN & Device Management**, you can delete it safely.

## 5.8 Devices already registered with Apple
If your Apple Developer account already lists devices (registered by hand, through Xcode, or by another tool), bring them into the store instead of re-registering them. Manual mode assumes the profile at `PROV_PATH` already includes them: if you are not sure, regenerate it in the portal after importing (5.4 steps 2–4). With App Store Connect automation the store regenerates it for you.

1. **Admin → Devices → Import existing devices**, then either:
   - **Import from Apple** (only with App Store Connect automation): every iOS device of the team is imported. *Enabled* devices become **approved**, *disabled* ones **disabled**.
   - **Import file**: a tab- or comma-separated file with the UDID first, then the name and, optionally, the platform. A header row (`Device ID` or `UDID`) is allowed, so the store's own `apple-devices.txt` works. Without automation, copy the UDIDs and names from **Certificates, IDs & Profiles → Devices** in the portal. Non-iOS rows, malformed UDIDs and UDIDs already in the store are skipped and listed.
2. Imported devices are **approved** but **unassigned**. Link each one to its owner:
   - **The owner registers the phone** (5.2). Because the UDID is already known, it is linked to their account immediately and they see *“now linked to your account”*. No approval and no re-sign is needed.
   - **Admin → Devices → Assign** with the owner's email. If they have logged in before, the device is linked now; otherwise it is linked the first time someone logs in with that email.
   - For many devices at once: **Admin → Devices → Import existing devices → Assign owners** with a file of `udid,email` rows (one per device, header optional). It works like **Assign** for each row, and skips devices that are not in the store yet or already belong to someone.
3. If someone registers a phone that is already linked to (or assigned to) another account, nothing changes, they see a warning, and admins are notified. Use **Assign** to move it.

Imported devices count toward the device quota like any other (Apple already counts them), but the quota never blocks an import. When an import adds approved devices and apps are already published, the usual follow-up runs: `apple_sync` with automation, otherwise `resign_all`.

## The loop from now on
| Event | You do |
|---|---|
| New user | They log in and register their phone (5.2). You approve; run 5.4 (automatic with App Store Connect automation). |
| Phone already in the Apple account | Import it, then assign it or let the owner register it (5.8). No portal steps |
| New app or version | Upload or sync → Sign → Publish (nothing, for a source with automatic signing and publishing) |
| A version turns out to be bad | **Version history → Unpublish**; sign and publish another one |
| Push certificate renewed (yearly, only with [app sync](11-app-sync.md#renewing-every-year)) | Renew it with the same Apple Account and replace the file |
| Profile renewed (yearly) | Replace the file → Re-sign all apps → enter the new expiry dates (automatic with App Store Connect automation) |

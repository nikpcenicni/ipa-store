# Apple Developer Portal: exact click-path (manual)

By default these steps are done by a human. With the opt-in App Store Connect automation (`ASC_ENABLED=1`, [install/02 §2.7](install/02-apple-signing.md#27-optional-automate-with-the-app-store-connect-api)) the store does §A and §B itself through Apple's official API. It never browser-automates the portal.

## A. Register new devices
1. In the store UI go to **Admin → Devices**, approve the pending device(s).
2. Click **Download Apple import file** (`apple-devices.txt`; same as `GET /api/admin/devices/export.txt`). Optionally check it: `python3 scripts/validate-udid-csv.py apple-devices.txt`.
3. Open <https://developer.apple.com/account> → **Certificates, Identifiers & Profiles**.
4. Left sidebar → **Devices** → click the blue **“+”** button.
5. Choose **Register Multiple Devices**, set Platform **iOS, iPadOS, tvOS, watchOS** (file platform is `ios`), click **Choose File**, select `apple-devices.txt`, **Continue** → review → **Register**.
   (Already-registered UDIDs are skipped/rejected by Apple; that is fine.)

## B. Regenerate the Ad Hoc provisioning profile
1. Sidebar → **Profiles** → click your **Ad Hoc** profile (distribution type *Ad Hoc*).
2. Click **Edit**.
3. In the device list tick **Select All** (or every device you want) → **Save**.
4. Click **Download** → you get `<name>.mobileprovision`.
5. Copy it over `PROV_PATH` (e.g. `$CERTS_DIR/adhoc.mobileprovision`), then in the store UI click **Admin → Sources → Re-sign all apps**.

## Limits to remember
- **100 devices per device type per membership year.** Removing (disabling) a device in the portal does **not** free a slot until membership renewal. A "disabled" device in this app still counts toward the quota, as designed.
- The app blocks approval at `DEVICE_LIMIT` (100) and warns at `DEVICE_WARN` (80).
- The profile embeds the device list: apps signed with an old profile will **not** install on newly added devices until re-signed.

# App sync (optional)

iOS does not let an app or a website see what is installed. Without app sync the store therefore goes by what it delivered, and cannot notice when someone deletes an app. App sync lets the device itself report it, through a small management (MDM) profile that each user can choose to install.

## What it can and cannot do
| | |
|---|---|
| Reads | the installed version of **the store's own apps**. The store names them in its question, so iOS never reports another app |
| Who sees it | the user, and the store's admins: an app's admin page lists the synced devices that have it, with the version. Devices without app sync only add to its number |
| Permission | one: *inspect installed applications*. iOS enforces it, and refuses to let a profile gain permissions later |
| Cannot | see other apps, change settings, install or remove anything, lock or erase the device |
| Removal | any time in **Settings → General → VPN & Device Management** |

- iOS accepts one management profile per device. A phone managed by a company or school cannot use app sync; it keeps the normal tracking.
- The installation screen warns that an administrator can manage the device. That text is Apple's and the same for every MDM.
- Nothing changes for devices without the profile.

## 1. Get a push certificate
Apple wakes managed devices only for servers with an **MDM push certificate**. It is free and valid for a year. It is not a signing certificate: it cannot sign apps.

1. Create a key and a request, on a computer you trust:
   ```bash
   openssl req -new -newkey rsa:2048 -nodes -keyout mdm-push.key -out mdm-push.csr -subj "/CN=ipa-store app sync/C=US"
   ```
2. The request has to be signed by a registered MDM vendor. [mdmcert.download](https://mdmcert.download/), run by the MicroMDM project, does that for free: sign in, upload `mdm-push.csr` and download the signed request.
3. Open <https://identity.apple.com/pushcert/>, sign in with an Apple Account that will still be yours next year, choose **Create a Certificate** and upload the signed request.
4. Download the certificate and name it `mdm-push.pem`. Check that it belongs to the key (both lines must be the same), and that it is an MDM certificate (the subject contains `com.apple.mgmt`):
   ```bash
   openssl x509 -in mdm-push.pem -noout -pubkey | openssl sha256
   openssl pkey -in mdm-push.key -pubout | openssl sha256
   openssl x509 -in mdm-push.pem -noout -subject -enddate
   ```

Keep `mdm-push.key` as safe as your `.p12`, and never commit it.

## 2. Turn it on
**Compose:** put both files in `CERTS_DIR`, readable by the backend like the other files there, and set `MDM_ENABLED=1` in `.env`. Then `docker compose up -d`.

**Kubernetes:** create the certs Secret again with the two files added:
```bash
kubectl -n ipa-store create secret generic ipa-store-certs \
  --from-file=dist.p12=./dist.p12 --from-file=adhoc.mobileprovision=./adhoc.mobileprovision \
  --from-file=mdm-push.pem=./mdm-push.pem --from-file=mdm-push.key=./mdm-push.key \
  --dry-run=client -o yaml | kubectl apply -f -
```
Include `AuthKey.p8` as well if you use App Store Connect automation. Then set `config.mdm.enabled: true` and upgrade the release.

The backend must be able to reach `api.push.apple.com` on port 443, over HTTP/2. No new route is needed in the proxy.

Enter the certificate's expiry date (`-enddate` in step 1) under **Admin → Devices → Certificate and profile expiry**, so the store can warn you before it runs out.

## 3. Install the profile on a device
In Safari on the registered and approved device:
1. **My devices → App sync → Get the app sync profile** → **Allow**.
2. **Settings → Profile Downloaded → Install**, and confirm the warning. Do this within an hour; after that, download it again.
3. Within a minute, **My devices** shows *Synced …*. The app then shows *Read from this device by app sync* under **Updates**.

The device is asked again two minutes after each download, when the app is opened, and every `MDM_SYNC_HOURS` (24). A locked device answers when it is next unlocked.

## Renewing every year
Before the certificate expires, repeat step 1, but choose **Renew** next to the existing certificate at identity.apple.com, **with the same Apple Account**. Replace the file (and the key, if you made a new one) and enter the new date under **Admin → Devices → Certificate and profile expiry**. The store warns you 30, 7 and 1 days before it; without a date it cannot. A new certificate instead of a renewed one has another identity: every user would have to remove the profile and install it again.

## Troubleshooting
| Symptom | Cause |
|---|---|
| No **App sync** section under My devices | It is off, you have no approved device, or the push certificate cannot be read. The backend log says `MDM_ENABLED=1 but app sync cannot work: …` |
| iOS refuses to install the profile | The device is not registered to your account and approved, the profile is older than an hour, or another management profile is installed |
| *Waiting for first sync* does not go away | The push does not get through. Look for `app sync:` in the backend log: *Apple refused the MDM push certificate* means a wrong or expired one, *cannot reach Apple's push service* a blocked connection |

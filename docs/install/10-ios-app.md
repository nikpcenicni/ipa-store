# iPhone and iPad app

An optional native app that works as the store on the device: browse, install and update apps, write reviews, report problems, and for admins, run the store. One app holds several accounts. It needs iOS or iPadOS 17 or later, and a store at least as new as the app (it needs the store's [app sign-in](../api-contract.md#app-sign-in-iphone-and-ipad-app)).

It comes unsigned, as `IPA-Store-X.Y.Z.ipa` on every [release](https://github.com/nikpcenicni/ipa-store/releases). Your store signs it with your certificate and profile, so it runs on your approved devices like every other app. Nothing changes at Apple or at your identity provider: a wildcard App ID covers it, and it uses the same login.

## Publish it in your store
**As a source (recommended), so new versions arrive by themselves:**
1. Add `api.github.com,github.com,objects.githubusercontent.com,release-assets.githubusercontent.com` to `SOURCE_ALLOWED_HOSTS` and restart the backend.
2. **Admin → Sources → Add source → GitHub releases** → `nikpcenicni/ipa-store` → **Check** → **Add**.
3. **Sign**, then **Publish** the newest version. To skip this next time, tick **Sign new versions automatically** and **Publish them once signed** for the source.

To get release candidates too, tick **Include pre-releases** when you add the source. Upgrade the store before publishing a newer app.

**By hand:** download the `.ipa` from the release and use **Admin → Sources → Upload .ipa**.

`SIGNING_TEAM_ID` must be set, as for any app signed with a wildcard profile. Without it the app installs but does not open.

## Install it on a device
1. In Safari, on a registered and approved iPhone or iPad: **Apps → IPA Store → Install**.
2. On the same page, tap **Open the app with this store's address filled in**, or open the app and type the address.
3. Tap **Sign In** and allow the app to use your store's site. If you are already signed in at your identity provider in Safari, there is nothing to type. **Use a different account** starts from an empty browser instead.

## What to expect
- **Apps** can show everything, only what is **Installed** (updates first) or what is **Not Installed**.
- **Installing** hands over to iOS, which asks to confirm and shows the progress on the Home Screen, exactly as from Safari.
- **Updates** are listed for the apps this device got from the store, whether from Safari or from the app. iOS does not let an app see what else is installed, so the store keeps a record per registered device of the versions it delivered. It can't see an app being deleted: correct that under **On this device** on the app's page.
- With [app sync](11-app-sync.md) set up, the device itself reports what is installed and none of the corrections below are needed.
- **Apps you already had** before the store kept records (0.4.0 and earlier): **Updates → Mark Installed Apps**, once per device.
- **Which device is this?** The app recognises its device by model. With two of the same model in your account, or a device imported without one, it asks once; change it later by touching and holding a device under **My Devices**.
- **In Safari** the store finds the device by its screen size, or remembers it from registering, from **Open in Safari** in the app, or from an earlier install. It shows *This device: …* on an app's page and under **My devices**, with **Change** when it could be another one. Safari itself never tells a site which device it is, so with two of the same model it may ask once.
- **Updating the app itself** closes it for a moment. If it was only *re-signed* (same version), delete it and install it again from Safari, as for any re-signed app.
- **Registering another device** still happens in Safari on that device; the app links to it.

## Several accounts
For example a personal and an admin account, or accounts at two stores. **Account → Add Account** signs in to another one, apart from Safari, so Safari's own sign-in is not reused. Then tap an account under **Account** to switch to it.

- Each account keeps its own sign-in, devices and reports. Apps install with the account this device is registered to; the app says so in the others.
- When an account's sign-in ends, or you sign out of it, the app asks which one to continue with. It never carries on as someone else by itself.
- When admin access has to be renewed and the identity provider signs in another person, nothing changes, and the next try asks who you are.

## Admin pages
Admins (the same OIDC group as on the web) get devices, library (sign, publish, unpublish, upload, and where each app is installed), sources, reports, signing, jobs, people and the audit log. Importing devices, assigning them in bulk, downloading the Apple import file and generating a certificate stay on the web.

## How long a sign-in lasts
| Setting | Default | Applies to |
|---|---|---|
| `APP_TOKEN_MAX_AGE` (Helm `config.appTokenMaxAge`) | 30 days | the sign-in |
| `SESSION_MAX_AGE` (Helm `config.sessionMaxAge`) | 12 hours | its admin pages, which then ask to sign in again |

Both count from the sign-in. Someone removed at the identity provider keeps browsing and installing in the app until their sign-in ends, so lower `APP_TOKEN_MAX_AGE` if that is too long; it applies to existing sign-ins at once.

**A lost phone:** its owner opens **My devices → App sign-ins** in any browser and ends that sign-in, or an admin does it under **Admin → People**. The app on the phone is signed out at its next request. Apps already installed keep working.

To sign everyone out now, web and app, restart the backend with a new `SESSION_SECRET`.

## Troubleshooting
| Message | Cause |
|---|---|
| *isn't an IPA Store, or runs a version too old for this app* | A typo in the address, or a store from before app sign-in: upgrade it |
| *The sign-in didn't complete* | The identity provider refused or the login timed out. The backend log has a line starting `OIDC callback failed` |
| *Register this device to install apps* | Your account owns no device. The phone may be approved but not linked to you: register it once in Safari, or ask an admin to assign it |
| *No approved device* | As on the web: an admin still has to approve one of your devices |

To build the app yourself, see [ios/README.md](../../ios/README.md).

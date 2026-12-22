# IPA Store for iPhone and iPad

A SwiftUI app for iOS and iPadOS 17 and later, with no dependencies. Operators: see the [guide](../docs/install/10-ios-app.md).

## Requirements
macOS with Xcode 26 (the app uses the iOS 26 SDK for Liquid Glass). If `xcodebuild` says it needs Xcode, prefix commands with `DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer`.

## Run it
```bash
KEEP_STORE=1 PYTHON=backend/.venv/bin/python ios/scripts/ui-tests.sh    # a store with sample data on http://localhost:8000
open ios/IPAStore.xcodeproj
```
In a debug build these environment variables (Xcode scheme, or `launchEnvironment` in a test) help: `IPA_STORE_ADDRESS` fills in the address, `IPA_STORE_DEV_EMAIL` and `IPA_STORE_DEV_ADMIN=1` pick the dev-login user (several, separated by commas, for the accounts you add one after the other), `IPA_STORE_RESET=1` starts signed out. Plain `http` is accepted for `localhost` and `.local` only.

Installing apps never works in a simulator; everything before the hand-over to iOS does.

## Test it
```bash
xcodebuild test -project ios/IPAStore.xcodeproj -scheme IPAStore -only-testing:IPAStoreTests -destination 'platform=iOS Simulator,name=iPhone 17 Pro'
PYTHON=backend/.venv/bin/python ios/scripts/ui-tests.sh                                          # iPhone and iPad
PYTHON=backend/.venv/bin/python ios/scripts/ui-tests.sh "iPhone SE (3rd generation),OS=17.5"     # the oldest iOS
```
When `ios/` changes, CI runs the unit tests on an iPhone simulator and builds the IPA. The UI tests start a real backend, sign in through the system sheet and keep a screenshot of every screen in the result bundle. Run them when `ios/` or the API changes.

## Build the IPA
```bash
ios/scripts/build-ipa.sh                                              # ios/build/IPA-Store-<version>.ipa, unsigned
DEFAULT_STORE=https://store.example.com ios/scripts/build-ipa.sh      # with your address already filled in
```
Upload it to a store, which signs it. The version comes from [`VERSION`](../VERSION) at build time; never set it in the project.

## Map
| Path | |
|---|---|
| `IPAStore/Core/` | No UI: models of the [API contract](../docs/api-contract.md), HTTP client, PKCE sign-in, Keychain, version order, install status. Unit-tested |
| `IPAStore/App/` | `AppModel` (session and user data), `Navigator`, sign-in screen, and the layouts |
| `IPAStore/Store/`, `Account/`, `Admin/` | Screens. Admin requests go through `AdminModel` |
| `IPAStore/UI/` | Shared pieces. `Glass.swift` is the only place that asks for iOS 26 |
| `IPAStore/AppIcon.icon` | Layered icon (Icon Composer); Xcode derives the flat icons for older systems and for the store |

New files are picked up by themselves (synchronized folders).

## Rules
- **Two layouts, one state.** Compact width gets tabs, regular width a sidebar, and a window can change between them at any moment. Keep places in `Navigator` and check the size class, never the device.
- **The token goes only to the store's origin.** Every request goes through `APIClient`, which refuses other hosts and redirects to them. Never log it or put it in a URL.
- **Decode leniently.** Enumerations from the API need an `unknown` case: the app may be older than the store.
- **iOS 17 is the minimum.** Put anything newer behind `if #available` in `UI/`.
- **Glass is for floating controls**, not for content such as cards and rows.
- **No capabilities.** A wildcard Ad Hoc profile grants none (push, App Groups, associated domains), so signing drops them.

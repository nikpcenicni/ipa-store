# Upstreaming the zsign patches

The backend image builds [zsign](https://github.com/zhlynn/zsign) at a pinned commit (`ZSIGN_COMMIT` in
[`backend/Dockerfile`](../Dockerfile)) and applies two patches from this directory:

| Patch | Adds | Upstream status |
|---|---|---|
| [`per-bundle-entitlements.patch`](per-bundle-entitlements.patch) | `ZSIGN_ENTITLEMENTS_DIR`: each bundle signed with its own entitlements file | Prepared below, not submitted |
| [`p12-password-env.patch`](p12-password-env.patch) | `ZSIGN_P12_PASSWORD`: the password from the environment when `-p` is not given | Prepared below, not submitted |

Until upstream merges them the store carries both, and a zsign bump can break them (the image build then fails at
`git apply`). Submit them as **two separate pull requests**: they are independent (different files, either order), and
small single-purpose PRs are easier to review. Nothing here has been submitted; the maintainer of this repo does it by
hand with the steps at the end.

Both were checked at `ZSIGN_COMMIT` `9299685bab7ef99827e06e5dfda93af747386590` (also upstream `master` on
2026-12-21): they apply with `git apply --check`, and
zsign builds with both on macOS (`build/macos`, Homebrew OpenSSL 3). The password patch was tested with a throwaway
self-signed `.p12` (`zsign -C`: the variable opens it, a wrong value fails, `-p` still wins). The per-bundle patch was
tested with an ad-hoc sign (`-a`) of a folder holding an app and an extension, together with `-b`: the extension's
entitlements file was looked up under its rewritten id and was the one signed into it (`codesign -d --entitlements`).

## PR 1: per-bundle entitlements

**Title:** `feat: per-bundle entitlements via ZSIGN_ENTITLEMENTS_DIR`

**Description:**

> ### Motivation
> `-e` applies one entitlements file to every executable in the bundle. An app extension (`PlugIns/*.appex`,
> `Extensions/*.appex`) or a nested app (a watch app) then gets the main app's entitlements, including its
> `application-identifier`. iOS checks that the `application-identifier` matches the bundle's own
> `CFBundleIdentifier`, so the extension does not load (widgets, share and notification extensions silently do
> nothing). With a wildcard provisioning profile every bundle can be signed with one profile, but each one still needs
> its own `application-identifier` (and keychain groups).
>
> ### Behaviour
> When the environment variable `ZSIGN_ENTITLEMENTS_DIR` is set to a directory, every bundle zsign signs (the main
> app, each extension, each nested app) whose `<dir>/<CFBundleIdentifier>.plist` exists is signed with that file
> instead of the shared `-e` entitlements. Bundles without a file keep the `-e` (or profile) entitlements, so
> nothing changes when the variable is unset. The id is the one zsign signs with, so after `-b` it is the rewritten
> id. Ids that start with `.` or contain `/` or `\` are ignored, so a bundle id cannot name a path outside the
> directory. For each bundle that gets its own file zsign logs `>>> Entitlements: <bundle id> (per bundle)`.
>
> It is an environment variable rather than an option so that the getopt string and the `SignFolder` signatures stay
> unchanged; I'm happy to turn it into a `--entitlements_dir` option instead if you prefer.
>
> ### Usage
> ```bash
> mkdir ents
> cp widget.plist ents/com.example.app.widget.plist      # application-identifier TEAMID.com.example.app.widget
> ZSIGN_ENTITLEMENTS_DIR=$PWD/ents zsign -k dev.p12 -p 123 -m adhoc.prov -e app.plist -o out.ipa in.ipa
> ```
>
> ### Implementation
> `ZBundle::SignNode` becomes a small wrapper that swaps `m_pSignAsset->m_strEntitleData` for the bundle's file,
> calls the previous body (renamed `SignNodeImpl`) and restores it. No other code paths change.

**Files:** `src/bundle.cpp`, `src/bundle.h` (from [`per-bundle-entitlements.patch`](per-bundle-entitlements.patch)).
Before committing, change the code comment `// ipa-store patch: per-bundle entitlements. When ...` to
`// Per-bundle entitlements: when ...` (step 4 below does it), and add the README lines in step 5.

## PR 2: password from the environment

**Title:** `feat: read the p12 / private key password from ZSIGN_P12_PASSWORD`

**Description:**

> ### Motivation
> `-p` puts the password on the command line, where any process on the host (or in the container) can read it with
> `ps` or from `/proc/<pid>/cmdline`. Services that call zsign (signing servers, CI) have no other way to pass it.
>
> ### Behaviour
> When `-p` is not given, zsign reads the password from the `ZSIGN_P12_PASSWORD` environment variable (a process's
> environment is readable only by the same user and root). `-p` still wins, and nothing changes when the variable is
> unset. It applies everywhere the password is used (signing and `-C`). The `-h` text mentions the variable.
>
> ### Usage
> ```bash
> ZSIGN_P12_PASSWORD=123 zsign -k dev.p12 -m dev.prov -o output.ipa demo.ipa
> ```

**Files:** `src/zsign.cpp` (from [`p12-password-env.patch`](p12-password-env.patch)), plus the README lines in step 5.

## Steps for the maintainer (by hand; nothing is automated)

1. Fork <https://github.com/zhlynn/zsign> on GitHub, then clone the fork and check out upstream's current `master`:
   ```bash
   git clone https://github.com/<you>/zsign.git && cd zsign
   git remote add upstream https://github.com/zhlynn/zsign.git && git fetch upstream
   git switch -c per-bundle-entitlements upstream/master
   ```
2. Apply the patch (the text above the first `diff --git` line is ignored by `git apply`). If upstream moved on and it no
   longer applies, use `git apply -3`, or apply it at the pinned commit and rebase:
   ```bash
   git apply --check /path/to/ipa-store/backend/zsign/per-bundle-entitlements.patch
   git apply /path/to/ipa-store/backend/zsign/per-bundle-entitlements.patch
   ```
3. Build and run the smoke test (macOS shown; Linux is `cd build/linux && make clean && make`):
   ```bash
   cd build/macos && PKG_CONFIG_PATH="$(brew --prefix openssl@3)/lib/pkgconfig" make clean all && cd ../..
   ./bin/zsign -v
   ```
   Then sign a real IPA that has an extension, with `ZSIGN_ENTITLEMENTS_DIR` pointing at a directory holding
   `<extension bundle id>.plist`, check for the `(per bundle)` log line, and check the result on a device (or with
   `codesign -d --entitlements - Payload/X.app/PlugIns/Y.appex/Y` on macOS).
4. Reword the code comment so it does not mention this project:
   ```bash
   sed -i.bak 's#// ipa-store patch: per-bundle entitlements. When#// Per-bundle entitlements: when#' src/bundle.cpp && rm src/bundle.cpp.bak
   ```
5. Document it in `README.md`, under the `-e, --entitlements` line of the Usage block (keep the README's alignment):
   ```text
                           Set ZSIGN_ENTITLEMENTS_DIR=<dir> to sign each bundle whose <dir>/<bundle id>.plist
                           exists with that file instead (app extensions keep their own identity).
   ```
   For PR 2, under the `-p, --password` line:
   ```text
                           (or set ZSIGN_P12_PASSWORD, which keeps it off the command line)
   ```
6. Commit, push to the fork and open the PR with the title and description above:
   ```bash
   git commit -am "feat: per-bundle entitlements via ZSIGN_ENTITLEMENTS_DIR"
   git push -u origin per-bundle-entitlements
   ```
   Open the PR at `https://github.com/<you>/zsign/pull/new/per-bundle-entitlements` against `zhlynn/zsign` `master`.
7. Repeat steps 1 to 6 for PR 2 on a branch `p12-password-env` with `p12-password-env.patch` (no step 4).
8. After a PR merges: bump `ZSIGN_COMMIT` in `backend/Dockerfile` to a commit that contains it, delete the patch file
   and its `COPY` / `git apply` lines, rebuild the image (CI's `build (backend)` job) and run the signing tests and a
   real-device install. When both are upstream, remove the Known gaps row in [`ROADMAP.md`](../../ROADMAP.md).

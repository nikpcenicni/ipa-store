# Releasing (maintainers)

The rules for **which** number changes and **when** are in [CONTRIBUTING.md › Versioning](../CONTRIBUTING.md#versioning).
This page is the procedure. Publishing is automated: pushing a tag `vX.Y.Z` runs
[`.github/workflows/release.yml`](../.github/workflows/release.yml).

## What a release publishes

| Artifact | Where | Tags |
|---|---|---|
| Backend image | `ghcr.io/nikpcenicni/ipa-store-backend` | `X.Y.Z`, `X.Y`; `X` from 1.0.0; `latest` for the highest final release |
| Frontend image | `ghcr.io/nikpcenicni/ipa-store-frontend` | same |
| Helm chart | `oci://ghcr.io/nikpcenicni/charts/ipa-store` | `--version X.Y.Z` (chart `version` = `appVersion` = `X.Y.Z`) |
| iPhone and iPad app | attached to the GitHub release | `IPA-Store-X.Y.Z.ipa`, unsigned; every store signs it itself. Its iOS version is `X.Y.Z` without a pre-release suffix, its build number the commit count |
| GitHub release | Releases page | notes from the `CHANGELOG.md` section, packaged chart and app attached |

Pre-releases (`X.Y.Z-rc.N`) publish only the exact `X.Y.Z-rc.N` image tag and chart version, and are marked as
pre-releases on GitHub. A patch on an older `release/X.Y` line moves `X.Y` but not `latest`.

Builds of `main` that change `backend/`, `frontend/` or `VERSION` are published as `:main` and `:sha-<short>`, reporting the version `X.Y.Z+main.<sha>` (the last
release plus build metadata). They are for testing, never for production.

The workflow refuses to publish if the tag differs from `VERSION`, the chart, or `package.json`, if `CHANGELOG.md` has
no section for the version, if the tagged commit is not on `main` or a `release/X.Y` branch, or if CI fails.

CI is not repeated when it already passed on exactly the same files ([`scripts/ci-passed.sh`](../scripts/ci-passed.sh)):
in the release pull request, if its branch was up to date with `main`, or on `main` itself. Then a release takes a few
minutes. Otherwise it runs in full first, including the iOS tests. Pull requests run the iOS jobs only when `ios/` or the
workflow changed, so don't release while the last `ios` job on `main` is red.

## One-time setup
- Nothing to configure for the workflow itself: each job asks for the `GITHUB_TOKEN` permissions it needs
  (`packages: write` to publish, `contents: write` for the GitHub release). If an organization policy restricts
  `GITHUB_TOKEN`, allow those two.
- After the first release, make the three packages (`ipa-store-backend`, `ipa-store-frontend`, `charts/ipa-store`)
  public under **Packages → Package settings**, or document `imagePullSecrets` for users.
- Protect `v*` tags (**Settings → Rules → Rulesets → Tag rule**) so only maintainers can create them.

## Cutting a release
1. **Check that `main` is ready**: CI is green, `[Unreleased]` in `CHANGELOG.md` describes everything since the last
   release, and every breaking entry says what operators must do. For a minor or major release, run the manual part of
   [tests/checklist.md](../tests/checklist.md) on a staging install of `main` (a real iPhone install at least).
2. **Pick the version**:
   ```bash
   git switch main && git pull
   python3 scripts/version.py next          # e.g. "0.2.0  (minor: new or changed behaviour)"
   ```
   Use the suggestion unless you have a reason not to; you can name a version explicitly.
3. **Bump on a release branch**:
   ```bash
   git switch -c release-v0.2.0
   python3 scripts/version.py bump auto     # or: bump minor | bump 0.2.0 | bump 1.0.0-rc.1
   git diff                                 # VERSION, Chart.yaml, package.json, package-lock.json, CHANGELOG.md
   ```
   The bump moves `[Unreleased]` into a dated `## [0.2.0]` section, drops empty headings and updates the compare links.
   Edit the section if needed: put **Breaking** entries first and add an "Upgrading" note if steps are needed. Start each
   *Added* entry with a short name before a colon: the website lists those under *New in X.Y.Z*.
   Don't edit the versioned files by hand: the script also adds the new empty `[Unreleased]` section and compare link.
   Then update the example version in the install commands (`git grep -n '<previous version>' README.md docs/install docker`)
   and retake `docs/screenshots/` if the UI changed.
4. **Commit and merge**: `git commit -am "release: v0.2.0"`, push, open a pull request titled `release: v0.2.0`, and
   merge it once CI is green. Nothing else goes into a release pull request.
5. **Tag the merge commit on `main`** and push the tag:
   ```bash
   git switch main && git pull
   python3 scripts/version.py check --tag v0.2.0
   git tag -a v0.2.0 -m "v0.2.0" && git push origin v0.2.0
   ```
   **Without a local clone**: on GitHub open **Releases → Draft a new release → Choose a tag**, type `v0.2.0`, pick
   **Create new tag on publish**, target `main`, leave the title and notes empty and click **Publish release**. Check
   that `main` is at the release merge commit first. The workflow replaces the notes with the changelog section and
   attaches the chart. If verification fails, delete the release and the tag on GitHub, fix `main` and try again.
6. **Watch the `release` workflow** (verify → app, and ci if needed → images → chart → github-release), then check:
   ```bash
   docker pull ghcr.io/nikpcenicni/ipa-store-backend:0.2.0
   helm show chart oci://ghcr.io/nikpcenicni/charts/ipa-store --version 0.2.0
   ```
   Upgrade the staging install to the release and run `scripts/smoke.sh` and `helm test`.
7. **Announce** to the store's admins if the release has breaking changes or operator actions.

If the workflow fails before the `images` job, fix the problem on `main`, delete the tag
(`git push origin :refs/tags/v0.2.0 && git tag -d v0.2.0`) and tag again. Once images or the chart are published,
never reuse the number: fix forward with the next patch version.

## Release candidates
For risky releases (data, signing, Helm changes, every major), publish candidates first:
```bash
python3 scripts/version.py bump 1.0.0-rc.1    # then steps 4-6 with v1.0.0-rc.1
# fixes land on main with changelog entries, then:
python3 scripts/version.py bump 1.0.0-rc.2
# when a candidate has run on staging without problems:
python3 scripts/version.py bump 1.0.0         # collects the notes of all 1.0.0-rc.N into the 1.0.0 section
```

## Patching an older release
Only when `main` already contains unreleased changes that are not ready (or are breaking) and a fix cannot wait for the next release:
```bash
git switch -c release/0.2 v0.2.0              # once per minor line; push it
git cherry-pick -x <fix commit from main>
# add the fix under [Unreleased] in CHANGELOG.md on this branch, then:
python3 scripts/version.py bump patch          # 0.2.1
git commit -am "release: v0.2.1" && git push origin release/0.2
git tag -a v0.2.1 -m "v0.2.1" && git push origin v0.2.1
```
Then copy the `## [0.2.1]` section into `CHANGELOG.md` on `main` (below `[Unreleased]`) in a normal pull request.

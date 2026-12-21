---
name: release
description: Cut a release following the project's semantic versioning policy, with a version bump, a dated changelog section, a release pull request and a vX.Y.Z tag that publishes images, the Helm chart and a GitHub release. Use when asked to release, tag, bump the version or publish.
metadata:
  model-tier: fast
---

# Release

Policy: [CONTRIBUTING.md › Versioning](../../../CONTRIBUTING.md#versioning). Procedure: [docs/releasing.md](../../../docs/releasing.md). Follow the procedure; this is the short form.

| # | Step | Who |
|---|---|---|
| 1 | `main` CI green; `[Unreleased]` in `CHANGELOG.md` covers every user-visible change since the last tag (`git log --oneline $(git describe --tags --abbrev=0)..HEAD`); add missing entries in a normal PR first | agent |
| 2 | `python3 scripts/version.py next` and show the suggestion with its reason | agent |
| 3 | Confirm the version; for minor or major, confirm the manual checks in `tests/checklist.md` were run on staging | **human** |
| 4 | Branch `release-vX.Y.Z`, `python3 scripts/version.py bump <auto|X.Y.Z|X.Y.Z-rc.N>`, review the diff, put **Breaking** entries first | agent |
| 5 | Commit `release: vX.Y.Z` (nothing else), push, open a PR | agent |
| 6 | Merge the release PR once CI is green | **human** (or agent if told to) |
| 7 | On updated `main`: `python3 scripts/version.py check --tag vX.Y.Z`, then `git tag -a vX.Y.Z -m vX.Y.Z && git push origin vX.Y.Z` | agent, only after explicit approval to publish |
| 8 | Watch the `release` workflow until `github-release` succeeds; report the image tags, chart version and release URL | agent |

Never:
- edit `VERSION`, `Chart.yaml` versions or `package.json` versions by hand, or in a non-release PR;
- reuse a version number after its images or chart were published (fix forward with the next patch);
- move or force-push a published tag.

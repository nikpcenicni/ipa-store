---
name: release
description: Cut a release, with version bumps, a changelog summary, a git tag and image tags, and update the Helm chart. Use when asked to release, tag or publish a version.
metadata:
  model-tier: fast
---

# Release

1. Make sure CI is green on `main` (`.github/workflows/ci.yml`).
2. Choose `X.Y.Z` (semver: breaking config or API changes → major).
3. Bump:
   - `deploy/helm/ipa-store/Chart.yaml`: `appVersion: "X.Y.Z"`, plus increment the chart `version`
   - `frontend/package.json` `version`
4. Summarize the changes since the last tag (`git log --oneline vPREV..HEAD`), grouped by area, with any operator action called out (new env vars, re-sign needed, Helm values renamed).
5. Commit `release: vX.Y.Z`, tag `vX.Y.Z`, and push the tag. The `images` workflow publishes `ghcr.io/<owner>/ipa-store-{backend,frontend}:X.Y.Z`.
6. Verify the images exist, then: `helm upgrade ... --set backend.image.tag=X.Y.Z --set frontend.image.tag=X.Y.Z` on a staging install, and `helm test`.
7. If the ROADMAP status changed, update it in the same release.

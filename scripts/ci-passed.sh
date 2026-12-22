#!/usr/bin/env bash
# Succeeds when the `ci` workflow already passed on exactly the files of a commit, so that a release need not repeat it.
#   scripts/ci-passed.sh <commit>        needs gh (GH_TOKEN) and the full history
# That is the case after a run on the commit itself, or, for a merge that added nothing, on the pull request's last commit.
set -euo pipefail

commit="$(git rev-parse --verify "$1^{commit}")"
tested=("$commit")
if head="$(git rev-parse --verify -q "$commit^2")" \
  && [ "$(git rev-parse "$commit^{tree}")" = "$(git rev-parse "$head^{tree}")" ] \
  && git merge-base --is-ancestor "$commit^1" "$head"; then   # up to date with main, so its CI ran on these files
  tested+=("$head")
fi
for sha in "${tested[@]}"; do
  url="$(gh run list --workflow ci.yml --commit "$sha" --status success --limit 1 --json url --jq '.[].url')"
  if [ -n "$url" ]; then echo "passed: $url" >&2; exit 0; fi
done
echo "no successful ci run for ${tested[*]}" >&2
exit 1

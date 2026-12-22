# Contributing

Thanks for helping. This is a small, self-hosted project, and the process is meant to stay light: one maintainer
review, green CI, a changelog line, and a release when there is something worth shipping.

- [Ground rules](#ground-rules)
- [Workflow](#workflow)
- [Running tests](#running-tests)
- [Changelog entries](#changelog-entries)
- [Versioning](#versioning)
- [When versions are bumped](#when-versions-are-bumped)
- [Releasing](docs/releasing.md) (maintainers)

## Ground rules
The hard rules in [AGENTS.md](AGENTS.md#hard-rules-never-break-never-temporarily-relax) apply to every contributor,
human or not. In short: Ad Hoc only, re-sign everything after an approval, Apple automation only through the official
API and only opt-in, never read or commit signing material, and outbound fetches only to allowlisted hosts. A pull
request that breaks one of them is not merged, whatever else it fixes.

Only distribute apps you have the right to; see [docs/ip-responsibility.md](docs/ip-responsibility.md).

## Workflow
1. **Discuss bigger changes first.** Open an issue for anything that adds a dependency, changes the API contract,
   Helm values or configuration, or touches signing. Small fixes can go straight to a pull request.
2. **Branch from `main`**: `feature/<topic>`, `fix/<topic>` or `docs/<topic>`. `main` must always be releasable.
3. **Keep commits logical.** One change per commit, subject line `area: imperative summary`
   (`backend: …`, `frontend: …`, `helm: …`, `docker: …`, `ci: …`, `docs: …`, `scripts: …`, `build: …`).
4. **API first.** When an API shape changes, update [docs/api-contract.md](docs/api-contract.md) first, then the backend,
   frontend and `scripts/smoke.sh` in the same pull request.
5. **Run the checks** for the areas you touched:

   | Area | Command |
   |---|---|
   | Backend | `cd backend && python -m pytest -q` |
   | Frontend | `cd frontend && npm run build && npx vitest run` |
   | Scripts and versions | `python3 -m pytest -q tests/ && python3 scripts/version.py check` |
   | Compose | `cp docker/.env.example docker/.env && docker compose -f docker/docker-compose.yml config -q` |
   | Helm | `helm lint deploy/helm/ipa-store --set baseUrl=https://x.example --set certs.existingSecret=c` |
   | Running stack | `BASE_URL=http://localhost:8080 scripts/smoke.sh` |

6. **Add a changelog entry** (next section) if users or operators will notice the change.
7. **Open the pull request** and fill in the template. CI must be green. A maintainer reviews and merges with a merge
   commit, so the branch's commits stay in history.

Do **not** edit `VERSION`, the chart's `version`/`appVersion` or `package.json`'s `version` in a feature pull request:
they only change in release commits (`scripts/version.py bump`). CI fails if they disagree.

## Running tests
CI uses Python 3.13 and Node 22. Install the dependencies once, from the repository root:

```sh
python3 -m venv backend/.venv
source backend/.venv/bin/activate          # in every new shell
pip install -r backend/requirements-dev.txt
(cd frontend && npm ci)
```

Then run the commands for the areas you touched, listed under [Workflow](#workflow). The tests need no Apple account
or real certificates. Two suites are not in that table:

- **End to end** (Playwright, run by CI): `cd e2e && npm ci && npx playwright install --with-deps chromium && npx playwright test`.
  It starts its own backend and frontend, so ports 8000 and 4173 must be free.
- **iOS** (macOS with Xcode 26): see [ios/README.md](ios/README.md#test-it).

## Changelog entries
[CHANGELOG.md](CHANGELOG.md) follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Add one line per
change under `## [Unreleased]`, in the right heading:

| Heading | For | Example |
|---|---|---|
| `Added` | new features, endpoints, settings, Helm values | `- Admin audit log page.` |
| `Changed` | changes to existing behaviour | `- Install links expire after 30 minutes instead of 15.` |
| `Deprecated` | still works, will be removed | ``- `SOURCES_CONFIG` is deprecated; use `SOURCES_FILE`.`` |
| `Removed` | removed features or settings (always breaking) | ``- **Breaking**: `SOURCES_CONFIG` removed; rename it to `SOURCES_FILE`.`` |
| `Fixed` | bug fixes | `- Re-sign no longer skips superseded versions.` |
| `Security` | vulnerabilities fixed | `- Reject redirects to non-allowlisted hosts.` |

- Write for operators: what changed and what they must do. Start breaking entries with `**Breaking**:` and state the
  required action.
- No entry is needed for refactors, tests, CI or contributor-only docs.

## Versioning
The project follows [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html): `MAJOR.MINOR.PATCH`, with
pre-releases as `X.Y.Z-rc.N`.

**One version for everything.** The backend image, the frontend image, the Helm chart (`version` and `appVersion`)
and the git tag `vX.Y.Z` all carry the same number, kept in the root [`VERSION`](VERSION) file and checked by
`scripts/version.py check`. A chart-only fix is a patch release of the whole project.

### What the version protects (the public interface)
A change is **breaking** if an operator who upgrades without changing anything would see something stop working, or
must take an action. The interface is:

| Surface | Breaking | Not breaking |
|---|---|---|
| HTTP API ([docs/api-contract.md](docs/api-contract.md)) | removing or renaming an endpoint or field, changing a type or status code, new required input | new endpoint, new optional input, new response field |
| Configuration (environment variables) | removing or renaming a variable, changing a default in a way that changes behaviour, a new required variable | new optional variable with a safe default |
| Helm values | renaming or removing a key, changing a default that changes rendered resources incompatibly | new key with a default that renders the same as before |
| Docker Compose | renamed services or volumes, changed mounts or ports | new optional profile or service |
| Data | a schema change that is more than a new table, any change that needs a manual migration or makes a downgrade unsafe | new tables (created on start-up) |
| Images | renamed image, changed exposed port, user id (`10001`), or mount paths (`/data`, `/storage`, `/certs`) | base image updates |
| Platform requirements | raising the minimum Kubernetes, Helm, Docker or iOS version | |
| Signing and installs | anything that forces users to re-enroll devices | a change that triggers a one-time automatic re-sign |

Not part of the interface: the UI's layout and wording, log messages, internal Python and TypeScript modules, and
the order of jobs. Adding a metric is a minor change; renaming or removing one is breaking.

### Which number changes

| The release contains… | From 1.0.0 | Before 1.0.0 (now) |
|---|---|---|
| a breaking change (`**Breaking**` or `Removed`) | **major** `1.4.2 → 2.0.0` | **minor** `0.4.2 → 0.5.0` |
| new features or behaviour changes (`Added`, `Changed`, `Deprecated`) | **minor** `1.4.2 → 1.5.0` | **minor** `0.4.2 → 0.5.0` |
| only fixes (`Fixed`, `Security`) | **patch** `1.4.2 → 1.4.3` | **patch** `0.4.2 → 0.4.3` |
| only docs, tests, CI or refactoring | no release | no release |

`python3 scripts/version.py next` applies this table to the `[Unreleased]` section and prints the next version.

**Before 1.0.0** the project is usable but still settling: a minor release may break things, and its notes say how
to upgrade. **1.0.0** is released when the "verify against real systems" milestone in [ROADMAP.md](ROADMAP.md) is
done (a real Apple team, a real iPhone, a real IdP and the Helm chart on a real cluster), with no known breaking
changes pending. From then on, breaking changes only come with a major version.

### Deprecation
Prefer deprecating to breaking. Keep the old name working (an environment variable alias, a duplicated field) for
at least one minor release, log a warning when it is used, and list it under `Deprecated`. Remove it in the next major
version (before 1.0.0: in a later minor version) under `Removed`, marked **Breaking**.

## When versions are bumped
Versions are bumped **only by a maintainer, only in a release commit**, never in feature pull requests.

| Trigger | Release | Timing |
|---|---|---|
| A security fix is merged | patch | as soon as it is merged, aiming for 72 hours from report |
| A bug fix that breaks installs, signing or enrollment is merged | patch | as soon as it is merged |
| Other fixes are merged | patch | batched, within about two weeks |
| A feature is merged | minor | when the feature set is coherent, at most about a month after the first unreleased feature |
| A breaking change is merged | major (minor before 1.0.0) | together with its upgrade notes. Use a release candidate (`-rc.N`) when it touches data, signing or the Helm chart |
| Only docs, tests or CI changed | none | |

Only the latest minor release gets fixes. A security fix may be back-ported to the previous minor on request, from a
`release/X.Y` branch. The full procedure is in [docs/releasing.md](docs/releasing.md).

# Definition of Done / pre-launch checklist

Legend: **AUTO** = runnable command, **MANUAL** = human step.

| # | Item | How |
|---|---|---|
| 1 | `docker compose up` starts backend + frontend + caddy (+ optional authentik/gotify) | AUTO `cd docker && docker compose config -q && docker compose up -d --build && docker compose ps` |
| 2 | OIDC login works; admin sees /admin/*, regular user does not | MANUAL real IdP login with admin + non-admin user. AUTO (dev): `smoke.sh` checks `/api/me` 401 → dev-login admin |
| 3 | `/register/profile` returns valid mobileconfig | AUTO `scripts/smoke.sh` (content-type + plistlib parse). MANUAL: iPhone installs it |
| 4 | UDID callback lands in DB as pending | AUTO `scripts/smoke.sh` (fake PKCS7-wrapped plist → 301 → device listed) |
| 5 | Admin approves → resign-all job completes → apps re-signed | AUTO `smoke.sh` (approve 202, resign-all 202); with `SMOKE_IPA=… ` full sign/publish. Check job status in Admin UI |
| 6 | export.txt matches Apple import format | AUTO `python3 scripts/validate-udid-csv.py apple-devices.txt`; `python3 -m pytest -q tests/`. MANUAL: real import into Apple portal |
| 7 | Source sync detects new version from test AltStore JSON | AUTO `python3 scripts/make-test-source.py --out-dir /tmp/src --ipa --version 1.0 && python3 -m http.server 9999 -d /tmp/src`, add source `http://localhost:9999/source.json` (host `localhost` in `SOURCE_ALLOWED_HOSTS`), sync; regenerate with `--version 1.1`, sync again → `new_versions: 1` |
| 8 | zsign signs a test IPA; manifest generated; itms-services link renders | AUTO with `ZSIGN_BIN=/app/scripts/fake-zsign.sh` (or any path) and `SMOKE_IPA=/tmp/src/Test-1.0.ipa scripts/smoke.sh`. MANUAL: real zsign + real iPhone install |
| 9 | `/metrics` Prometheus format; Gotify/email fire | AUTO `smoke.sh` (`ipa_store_` present). MANUAL: set `GOTIFY_*`/`SMTP_*`, approve a device, confirm notification |
| 10 | Smoke test passes | AUTO `BASE_URL=http://localhost:8080 scripts/smoke.sh` |
| 11 | docs/manual-steps.md, docs/ip-responsibility.md exist | AUTO `test -f docs/manual-steps.md && test -f docs/ip-responsibility.md` |
| 12 | App Store Connect automation (optional) | AUTO `cd backend && python -m pytest -q tests/test_asc.py` (fake API). MANUAL: with a real key, approve a device → `apple_sync` registers it and creates a profile → `resign_all` → app installs |
| 13 | Existing devices: import and link | AUTO `cd backend && python -m pytest -q tests/test_device_links.py`; `smoke.sh` (import + assign). MANUAL: import the team's devices, register one from its phone → *linked*, apps install without a re-sign |
| 14 | Audit log page and CSV; rate limit on login and enrollment | AUTO `cd backend && python -m pytest -q tests/test_audit.py tests/test_ratelimit.py`; `smoke.sh` (audit list, CSV, bad date). MANUAL: Admin → Audit on an iPhone, filter, Load more, Download CSV opens in a spreadsheet without running formulas |
| 15 | iPhone and iPad app: sign in, browse, admin pages, several accounts | AUTO `ios/scripts/ui-tests.sh` (macOS with Xcode 26). MANUAL: install it from the store, sign in through the real IdP, install another app from it, update the app itself |
| 16 | Installed apps per device, from Safari and the app | AUTO `cd backend && python -m pytest -q tests/test_installs.py`; `cd e2e && npx playwright test tests/this-device.spec.ts`. MANUAL: install from Safari on an iPhone, the app shows it as installed, and the web page names the right device |
| 17 | App sync (optional) | AUTO `cd backend && python -m pytest -q tests/test_mdm.py` (simulated device). MANUAL: install the profile, *Synced* appears within a minute, delete an app, open the store's app, it goes back to *Get* |
| 18 | Uploads move to their source; unpublish | AUTO `cd backend && python -m pytest -q tests/test_link_github.py tests/test_source_automation.py tests/test_unpublish.py`. MANUAL: unpublish an old version, its install link answers 404 |
| 19 | Enrollment signature | AUTO `cd backend && python -m pytest -q tests/test_enroll_signature.py` (stand-in CA). MANUAL: register a real iPhone, it must **not** show *Not verified* under Admin → Devices; then try `ENROLL_REQUIRE_SIGNATURE=1` |
| 20 | End app sign-ins | AUTO `cd e2e && npx playwright test tests/app-sign-ins.spec.ts`. MANUAL: end the app's sign-in from the web, the app asks to sign in again |
| 21 | MDM push certificate warning | AUTO `cd backend && python -m pytest -q tests/test_signing_health.py`. MANUAL: enter its date under Admin → Devices |

## Pre-launch (MANUAL)
- [ ] DNS + HTTPS valid (`docs/https.md`), `BASE_URL` is https, `ALLOW_DEV_LOGIN=0`, `SESSION_SECRET` random.
- [ ] Certs outside repo, `CERTS_DIR` mounted read-only, `P12_PASSWORD` set; `.env` not committed.
- [ ] Real iPhone: profile install → UDID pending → approve → portal import → new profile → re-sign all → app installs and launches.
- [ ] Device quota behaviour: approval returns 409 at limit; warning shown at 80.
- [ ] `/metrics` not publicly reachable (Caddy private ranges / `METRICS_TOKEN`).
- [ ] Backups of `data` and `storage` volumes.

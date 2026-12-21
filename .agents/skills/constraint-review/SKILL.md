---
name: constraint-review
description: Review a diff or branch against the project's hard rules and common web-security issues before merge. Use before committing or merging any non-trivial change, and as the final step of team-build.
metadata:
  model-tier: reasoning
---

# Constraint review

Run the searches below on the changed files, read every hit and decide whether it is acceptable. Report findings as `file:line, rule, why, fix`.

## Hard-rule checks
```bash
git diff --name-only origin/main...HEAD
# 1. cert contents never read
X\(.*(p12|prov|mobileprovision)|read_bytes|read_text" backend/app | grep -iE "p12|prov"
# 2. password never logged
grep -rn --include=*.py "p12_password\|P12_PASSWORD" backend/app | grep -viE "redact|\*\*\*|config.py|cmd"
# 3. no shell
X=True|os\.system|os\.popen" backend/app
# 4. approval still triggers resign_all
grep -n "resign_all" backend/app/routes/admin_devices.py
# 5. no portal / App Store Connect automation
grep -rniE "appstoreconnect|api\.appstoreconnect|developer\.apple\.com/services" backend frontend scripts
# 6. no secrets or certs added
git diff --name-only origin/main...HEAD | grep -E "\.(p12|mobileprovision|pem|key)$|(^|/)\.env$"
```

## Review questions
- New `/api` routes: auth dependency? admin where needed? CSRF header on mutations? Ownership check for user-scoped data?
- New outbound HTTP: does it go through the host allowlist, with redirects re-checked and a size cap?
- New file writes: inside `STORAGE_DIR` / `/data` only? Atomic replace for signed IPAs? Path built from validated IDs, never from user strings?
- Quota logic still counts approved + disabled, and re-approving an already-counted device is not blocked?
- New env var documented in the contract, `.env.example`, Helm values and the install guide?
- UI: does any new admin action that changes the device list remind the operator about the Apple portal and re-signing?
- Tests: do they cover the 401, 403 and CSRF paths for new routes?

Finish by running every check listed in `AGENTS.md › Layout` and reporting the results.

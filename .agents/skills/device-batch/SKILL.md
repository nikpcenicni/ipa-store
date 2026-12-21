---
name: device-batch
description: Guide an operator through approving new devices and making apps installable on them, clearly separating what the agent may do from the human-only Apple Developer Portal steps. Use when asked to "add a device", "approve users" or "why can't X install".
metadata:
  model-tier: fast
---

# Device approval batch

The agent may use the store's admin API or UI. The agent **must not** operate the Apple Developer Portal, App Store Connect, or touch signing files. Those steps are handed to the human verbatim.

| # | Step | Who |
|---|---|---|
| 1 | List pending devices: `GET /api/admin/devices`; check quota (`quota.warning`, `quota.blocked`) | agent |
| 2 | Confirm with the operator which devices to approve (names, owners) | agent asks, human decides |
| 3 | Approve each: `POST /api/admin/devices/{id}/approve` with `X-Requested-With: ipa-store` | agent |
| 4 | Download the import file: `GET /api/admin/devices/export.txt`, then run `python3 scripts/validate-udid-csv.py apple-devices.txt` | agent |
| 5 | Import the file in the portal and regenerate the Ad Hoc profile (`docs/apple-portal-steps.md` §A, §B) | **human** |
| 6 | Replace the profile file (Compose: `$CERTS_DIR/adhoc.mobileprovision`; Kubernetes: update the certs Secret) | **human** |
| 7 | Once the human confirms 6: `POST /api/admin/resign-all`, then poll `GET /api/admin/jobs/{id}` until `succeeded` | agent |
| 8 | Tell the new users to open the store in Safari and install the apps | human |

If a job fails, show its `log` and `error` and map it to `docs/install/08-troubleshooting.md › Signing`. Do not retry more than once without operator input.

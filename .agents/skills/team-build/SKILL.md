---
name: team-build
description: Coordinate a large change across backend, frontend and infra by splitting it into parallel workstreams with strict directory ownership and a contract-first handoff. Use when a task touches two or more of backend/, frontend/, docker|deploy/.
metadata:
  model-tier: reasoning
  roles:
    lead: reasoning
    backend: balanced
    frontend: balanced
    infra: balanced
---

# Team build

Works with any agent runner that can start parallel workers (sub-agents, background sessions, separate CLI processes or separate people). If none is available, run the roles one after another yourself, in the same order.

## Roles and ownership
| Role | Tier | Owns (may write) | Must not touch |
|---|---|---|---|
| Lead | reasoning | `docs/api-contract.md`, `ROADMAP.md`, integration | implementation files, except small integration fixes |
| Backend | balanced | `backend/` | everything else |
| Frontend | balanced | `frontend/` | everything else |
| Infra/Test | balanced | `docker/`, `deploy/`, `scripts/`, `tests/`, `docs/` (not the contract) | `backend/`, `frontend/` |

Ownership is by directory: no two workers edit the same file. Workers do not commit. The lead reviews and commits in logical units.

## Procedure
1. **Lead: contract first.** Update `docs/api-contract.md` with every route, field, status code and env var involved. This is what makes parallel work possible.
2. **Lead: write one brief per worker**, containing:
   - its ownership row from the table above, verbatim
   - the hard rules from `AGENTS.md`, verbatim
   - the exact checks it must pass before reporting (see each area's skill)
   - an instruction to report contract ambiguities rather than silently diverging, and to list every decision it made
3. **Start the workers in parallel** with the model resolved for their tier from `.agents/models.yaml`.
4. **Lead: integrate** when all have reported:
   - run every check from `AGENTS.md › Layout`
   - start the backend with dev login and the fake zsign, then run `scripts/smoke.sh` (see `docs/install/09-local-development.md`)
   - run the `constraint-review` skill
   - resolve decisions the workers reported (e.g. state transitions), and update the contract if the code is right
5. **Lead: commit** per area and feature, never one giant commit (see `AGENTS.md › Commit style`).

## Brief template
```
You own ONLY <dir>/. Other workers are editing <other dirs> concurrently; do not touch them. Do not commit.
Read AGENTS.md and docs/api-contract.md first; the contract is authoritative.
Hard rules: <paste AGENTS.md hard rules>
Task: <specific deliverables, file layout>
Done when: <checks> pass. Report: files changed, check results, every decision or contract deviation.
```

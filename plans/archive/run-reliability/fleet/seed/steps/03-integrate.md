---
id: 03-integrate
status: pending
depends_on: [02-install]
touches:
@INTEGRATE_TOUCHES@lane: none
requirements: [R1]
@ROUTE@gate: python3 plans/adopt-plan-preflight/tools/child.py check-integrate@EXTRA_GATE@
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Run the checker in CI

## Change

- In `@WORKFLOW@`, run `python3 scripts/plan_preflight.py --all`. Keep all existing triggers, jobs and steps. Pin each new action to a full commit SHA. If you add a checkout step, set `persist-credentials: false` on it. If the file does not exist, create it with `permissions: contents: read`.
@LINT_STEP@@DOCKER_STEP@@ROUTED_STEP@- Write `docs/plan-preflight.md`. Give the command `python3 scripts/plan_preflight.py plans/<plan>`. Link it from `docs/README.md` if that file exists.
- Refresh the generated indexes if `scripts/build_indexes.py` exists. If a refresh changes the line endings of a whole file (for example CRLF to LF), write that in the evidence of this step.

## Resume notes

(none)

---
id: 09-pilot-lessons
status: done
depends_on: [08-pilot]
touches:
  - plans/run-reliability/fleet
  - plans/run-reliability/records/pilot-lessons.md
lane: none
gate: python3 plans/run-reliability/fleet/test_rollout.py && python3 plans/run-reliability/fleet/check_rollout.py prepared-fleet && test -s plans/run-reliability/records/pilot-lessons.md
claimed_by: claude cli-default
claimed_at: "2026-12-09T14:20:39Z"
evidence: gate passed 2026-12-09 (driver-verified)
---

# Apply pilot lessons before the fleet waves

## Change

Inspect the two checker invocations, negative fixture output and published file digests. Record what changed in child steps, CI or budget and why. If a fix affects a pilot’s delivered behavior, verify that target again. Keep the original pilot bundle, digests and receipts reproducible. Record any amendment with the supported fanout operation.

Render numbered waves for every remaining target that needs change. Include a later catch-up wave for repositories with active plans, including the LOS pilot when necessary. Keep the current parent worktree and other running plans isolated. Use a separate child name and branch for the parent repo’s own checker adoption and reconcile overlapping CI changes before final proof. Classify new targets discovered at inventory refresh. The gate proves that pilot, fleet, already-current and outstanding rows partition the inventory exactly once and all wave rows use the supported schema.

## Done when

The gate passes. Record the revision, commands and observed results. Preserve the evidence needed to resume.

## Resume notes

Orchestrator notes from the pilot, 2026-12-09. The pilot has three targets (owner decision, see step 08).

- All three children finished in their first attempt: one agent step each (`03-integrate`, or a script where the target has no workflow), the other steps were scripts. Fanout `verify` passed 3/3.
- **Finding 1, target lint.** One target runs `ruff check` and `ruff format --check` in its CI `test` job. Ruff rejected the byte-for-byte copy of `tests/test_plan_preflight.py` (I001, E402) and `scripts/plan_preflight.py` (I001). The child `04-verify` did not run the target's own lint, so the child passed and CI failed. The operator fixed it with one `fanout.py followup` commit: add both vendored files to `[tool.ruff] extend-exclude` in `pyproject.toml`, as the target already did for other template scripts. Change the recipe: the audit finds lint configuration (for example `[tool.ruff]`, `ruff.toml`, `.flake8`, `setup.cfg`) and the CI lint commands. The integrate step excludes the two vendored files from that linter (never edit the pinned files) and puts that file in `touches`. The verify step runs the target's lint command where one exists. In the remaining fleet, one more target has a `[tool.ruff]` section. Check all targets again from the actual base.
- **Finding 2, line endings.** One target had a generated index with CRLF line endings from a hand commit. The child regenerated it with LF. This is correct, but the diff shows the whole file. Record it in the child evidence when it happens.
- **Finding 3, publication.** The operator publishes with push, PR, a wait for all check runs on the exact child head, squash merge, deletion of the remote branch only, and a receipt. Keep the local child branch until step 11. A locked credential store stopped the operator's host tool once; the wave tools do not need it, publication does.
- The workflow that a script adds for a target with no CI has no `persist-credentials: false` on the checkout. An earlier rollout lesson asked for it. Decide once and write it in the seed.

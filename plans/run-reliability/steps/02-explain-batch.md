---
id: 02-explain-batch
status: pending
depends_on: []
touches:
  - lib/pick_step.py
  - tests/test_explain_batch.py
lane: none
gate: python3 tests/test_explain_batch.py && python3 scripts/check_context.py
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Explain the next batch without starting a run

## Change

Extend `lib/pick_step.py` with `explain PLAN_DIR --max N [--active IDs] [--skip IDs]`. Use the same step ordering, eligibility and clash rules as `ready`. Preserve existing output and exit behavior for `ready`. Do not create runtime state, create worktrees, execute gate text or run repository-supplied code.

Return a stable, documented machine-readable result for each step. Distinguish selected, already active, dependency pending, shared lane, overlapping path, explicitly skipped, status ineligible, template step and capacity reached. Name the blocking step and matching lane or path when known. Explain that one batch models declared constraints only. Show whether the canonical checker is present and print its command. Keep the preview read-only. Step 04c runs the authoritative checker on the driver dispatch path. A missing checker permits preview and is visible as an adoption gap.

In `tests/test_explain_batch.py`, run the CLI on scratch plans. Compare selected IDs and ordering with actual `ready` output for jobs 1, 2 and a larger pool. Cover active steps consuming slots, two glob patterns, a waiting operator, dependencies satisfied in a later wave, steps added between calls and an equal-lane pair. Check exit behavior for a bad path or invalid job count. Snapshot refs, worktrees, file bytes and an absent runtime directory before and after. Include a gate with a marker side effect and prove it did not run. Use your own fixtures so this step can run before step 01.

## Done when

The gate passes and the step records the commands, results and revision. Keep the gate and scope from the plan branch.

## Resume notes

(none)

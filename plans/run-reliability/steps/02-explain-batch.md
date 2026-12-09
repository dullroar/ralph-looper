---
id: 02-explain-batch
status: done
depends_on: []
touches:
  - lib/pick_step.py
  - tests/test_explain_batch.py
lane: none
gate: python3 tests/test_explain_batch.py && python3 scripts/check_context.py
claimed_by: claude cli-default
claimed_at: "2026-12-09T01:50:12Z"
evidence: gate passed 2026-12-09 (driver-verified)
---

# Explain the next batch without starting a run

## Change

Extend `lib/pick_step.py` with `explain PLAN_DIR --max N [--active IDs] [--skip IDs]`. Use the same step ordering, eligibility and clash rules as `ready`. Preserve existing output and exit behavior for `ready`. Do not create runtime state, create worktrees, execute gate text or run repository-supplied code.

Return a stable, documented machine-readable result for each step. Distinguish selected, already active, dependency pending, shared lane, overlapping path, explicitly skipped, status ineligible, template step and capacity reached. Name the blocking step and matching lane or path when known. Explain that one batch models declared constraints only. Show whether the canonical checker is present and print its command. Keep the preview read-only. Step 04c runs the authoritative checker on the driver dispatch path. A missing checker permits preview and is visible as an adoption gap.

In `tests/test_explain_batch.py`, run the CLI on scratch plans. Compare selected IDs and ordering with actual `ready` output for jobs 1, 2 and a larger pool. Cover active steps consuming slots, two glob patterns, a waiting operator, dependencies satisfied in a later wave, steps added between calls and an equal-lane pair. Check exit behavior for a bad path or invalid job count. Snapshot refs, worktrees, file bytes and an absent runtime directory before and after. Include a gate with a marker side effect and prove it did not run. Use your own fixtures so this step can run before step 01.

## Done when

The gate passes and the step records the commands, results and revision. Keep the gate and scope from the plan branch.

## Results

Revision of the code and tests: `288ed6b`.

| Command | Result |
| --- | --- |
| `python3 tests/test_explain_batch.py` | 15 tests passed |
| `python3 scripts/check_context.py` | All checks passed |
| `python3 -I lib/pick_step.py explain plans/run-reliability --max 2` | Selected `00b-pwsh-baseline` and `01-planner-guide`. The checker is absent (adoption gap). |

The shell suites (`tests/run.sh`, `tests/run-pwsh.sh`) did not run. The plan gives them to other steps at this time.

The module text of `lib/pick_step.py` documents the output format. `--max` is mandatory for `explain` and must be 1 or more. The behavior of `ready` does not change.

## Resume notes

(none)

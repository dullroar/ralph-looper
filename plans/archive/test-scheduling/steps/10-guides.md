---
id: 10-guides
status: done
depends_on: [08-contracts, 09-own-levels, 02c-suite-locals]
touches:
  - lib/PROMPT.md
  - docs/planning.md
  - docs/orchestration.md
  - docs/routing.md
  - docs/test-levels.md
  - docs/README.md
  - README.md
  - AGENTS.md
  - memory/test-ci-efficiency.md
  - memory/AGENTS.md
  - tests/test_runbook.py
lane: none
gate: python3 tests/test_runbook.py && python3 scripts/build_indexes.py --check && python3 scripts/check_context.py
claimed_by: claude claude-sonnet-5-5
claimed_at: "2026-12-15T01:41:19Z"
evidence: gate passed 2026-12-15 (driver-verified)
---

# Put each rule where one copy reaches its reader

## Change

Follow the section "Where guidance lives" of the [design](../design.md). Write in Simplified Technical English. Do not copy a rule into a second file: link to it.

- `lib/PROMPT.md`: while you work, run the tests that the step names, or the tests of the files that you change. Run the gate one time before you commit. Do not run a broader suite unless the step says so: the driver does it. In the step file, record the commit, each command, its result and each skipped check with its reason. A skipped check is not a pass. Keep the prompt short: each worker pays for each line.
- `docs/planning.md`: add worksheet lines for the focused gate, the owed level and the level times alone and under load. Replace the paragraph "Do not make a slow gate shorter" with the schedule: what belongs in a gate, when to set `test_level`, how to choose `regression_every`, and why a timed suite does not belong in a parallel gate. Keep the rule that a gate must prove the change of its step.
- `docs/planning.md`, also: set `step_timeout_minutes` from measured worker times. In the recorded runs, 95% of the merged attempts took less than 24 minutes and the longest took 110 minutes. A timeout of 180 minutes cost 9 hours in one step.
- `docs/orchestration.md`, also: the line `NEEDS ORCHESTRATOR` and its five reasons in the decision table. Replace the manual "unchanged repeat" advice with what the driver now does. Say what the orchestrator does for each reason.
- `docs/orchestration.md`: add the files `evidence.jsonl` and `logs/check-*.out` to "First look". Add decision table rows for a failed owed check, a failed checkpoint (exit 13), a failed acceptance, stale evidence and an owed contract check. Add a runnable example that the runbook test executes: a checkpoint fails, the orchestrator adds a repair step, the run finishes with `ACCEPTED`.
- `docs/routing.md`: the new protected key, the new driver checks in order, the capability words and exit 13.
- `README.md`: the levels in short, exit 13, the new capability words. Update the diagrams of "How it works": the stop rules after a failed attempt, the owed check before the merge, the checkpoint between batches, acceptance at the end, and fresh acceptance in the fan-out diagram.
- `AGENTS.md`: the new files in the file list.
- `memory/test-ci-efficiency.md`: the practices of this plan as of the date of the step. Rebuild the indexes.

## Do not change

The meaning of an existing rule. The examples that `tests/test_runbook.py` runs today must still pass. The gate.

## Done when

The gate passes. Record the revision, the commands, the results and each skipped check in this file.

## Resume notes

Work done in one commit on `step/test-scheduling/10-guides` (base `6322394`).

Commands and results:

- `python3 tests/test_runbook.py`: 6 tests, OK. This includes the new example `test_checkpoint_failure_repair_and_acceptance`: a checkpoint fails (exit 13), the orchestrator adds `02b-fix`, the run ends with `ACCEPTED`.
- `python3 scripts/build_indexes.py --check`: exit 0.
- `python3 scripts/check_context.py`: all checks ok.

Changes that the old runbook examples needed (the meaning of each rule is the same):

- The scratch clones now have `test-levels.toml` from step 09. The setup blocks remove it (`git rm`), so the examples run as a target without levels. Without this, acceptance ran the full suite of this repository in the clone and exited 13.
- A failed `script` step now stops at once (`NEEDS ORCHESTRATOR: ... script-unchanged`). The step is `blocked` in place of `pending`. The amendment commit sets `status: pending` again. The test expects `blocked` after the launch.

Skipped checks:

- `bash tests/run.sh` and `bash tests/run-pwsh.sh`. Reason: this step changes no driver. The gate does not name them. Remaining risk: none known. Next verification: step 11 runs the regression level.
- `RUNBOOK_DRIVER=pwsh` replay. Reason: the gate uses bash. The new example is bash only, like the other examples. Next verification: the full level runs the pwsh replay.

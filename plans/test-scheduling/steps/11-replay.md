---
id: 11-replay
status: pending
depends_on: [10-guides]
touches:
  - plans/test-scheduling/records/replay.md
  - tests/test_schedule_replay.py
lane: none
gate: python3 tests/test_schedule_replay.py && RUNBOOK_DRIVER=pwsh python3 tests/test_schedule_replay.py && python3 scripts/run_runner_tests.py default && test -s plans/test-scheduling/records/replay.md && python3 scripts/check_context.py
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Replay one plan on the old and the new runner and record the numbers

## Change

Write `tests/test_schedule_replay.py`. It measures criteria 1 to 6 and 10 of the [plan](../plan.md#acceptance-criteria) with a fake agent, script steps and fixed inputs. It uses no model and no network. `RUNBOOK_DRIVER=pwsh` selects the PowerShell driver, as in `tests/test_runbook.py`.

- Build one scratch target with a small real test suite, a declaration, 8 steps, `regression_every: 4` and one step that changes a shared fixture. Give the suite a counter file, so that the test can count each run of each level by the worker and by the driver.
- Run the plan with the runner of the starting commit of this plan (`git worktree` of that commit) and the full command in each gate. Run it again with the new runner and focused gates. Compare the counts with criterion 1.
- Compare the test IDs of acceptance with a full run on the same tree (criterion 2).
- Make each change of criterion 3 and ask for the verdict.
- Run the two fault cases of criterion 4.
- Run the existing suites of criterion 5 through their normal commands. Do not copy their assertions.
- Run the plan without a declaration on both runners and compare the output lines (criterion 6).
- Run the nine cases of step 03b on both runners and count the worker launches (criterion 10). Run `plans/test-scheduling/tools/retry_stats.py` on a synthetic ledger that has each kind of failed attempt, and compare its table 3 with the expected counts.

Write `records/replay.md`: for each criterion and each shell, the expected value, the measured value, the command and the commit. Record the wall time of both runs as an observation of this host. Do not claim a hosted result.

## Do not change

The acceptance criteria. If a criterion cannot pass as written, record the evidence and stop. The orchestrator asks the owner.

## Done when

The gate passes. Record the revision, the commands, the results and each skipped check in this file.

## Resume notes

The work is written. The gate cannot pass. Evidence is in `plans/test-scheduling/records/replay.md`.

- Written: `tests/test_schedule_replay.py` (both shells, criteria 1 to 6 and 10), `records/replay.md`.
- Passed in both shells: criteria 1, 2, 3, 4, 6 and the synthetic `retry_stats.py` check. `bash tests/run.sh`, `resume` group and `bash tests/run-pwsh.sh` pass.
- Failing command: `python3 scripts/run_runner_tests.py default` (exit 1, `No unittest cases in test_checkpoint.py`). `tests/test_checkpoint.py`, `tests/test_driver_evidence.py` and `tests/test_escalation.py` have no `unittest` cases and are not in `MANUAL` of `scripts/run_runner_tests.py`. Hosted CI has the same failure. Amendment needed outside `touches`.
- Failing command: `python3 scripts/run_runner_tests.py long-run` (exit 1, 2 failures). Expected cause: see 03b notes (`tests/test_long_run.py`, `docs/orchestration.md` example). Not read in detail.
- Criterion 10 cannot pass as written: case 9 on the old runner gives 4 launches, not 2. Total 25 in place of 23. New total 14 is right. Criterion 3 says 8 changes; its list has 9 (all stale). The owner decides.
- Working revision: the commit of this step on branch `step/test-scheduling/11-replay`.
- Observed phase: gate.
- Saved work: the two files above.
- Missing permission or path: `scripts/run_runner_tests.py` and the three test files are outside `touches`.
- Next verification: after the amendment, `python3 scripts/run_runner_tests.py default`, then the gate of this step.
- Skipped: the `default` and `long-run` suites do not pass; hosted CI not run; real-ledger numbers of criterion 10 not re-measured.

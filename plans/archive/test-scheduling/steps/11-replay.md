---
id: 11-replay
status: done
depends_on: [10-guides]
touches:
  - plans/archive/test-scheduling/records/replay.md
  - tests/test_schedule_replay.py
  - scripts/run_runner_tests.py
  - tests/test_long_run.py
  - tests/test_target_preflight.py
  - docs/orchestration.md
lane: none
gate: python3 tests/test_schedule_replay.py && RUNBOOK_DRIVER=pwsh python3 tests/test_schedule_replay.py && python3 scripts/run_runner_tests.py default && python3 scripts/run_runner_tests.py long-run && test -s plans/archive/test-scheduling/records/replay.md && python3 scripts/check_context.py
claimed_by: claude claude-sonnet-5-5
claimed_at: "2026-12-15T03:30:09Z"
evidence: gate passed 2026-12-15 (driver-verified)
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
- Run the nine cases of step 03b on both runners and count the worker launches (criterion 10). Run `plans/archive/test-scheduling/tools/retry_stats.py` on a synthetic ledger that has each kind of failed attempt, and compare its table 3 with the expected counts.

Write `records/replay.md`: for each criterion and each shell, the expected value, the measured value, the command and the commit. Record the wall time of both runs as an observation of this host. Do not claim a hosted result.

## Do not change

The acceptance criteria. If a criterion cannot pass as written, record the evidence and stop. The orchestrator asks the owner.


Orchestrator decisions (2026-12-14, after attempt 2; the record of attempt 1 found these):

- `tests/test_checkpoint.py`, `tests/test_driver_evidence.py` and `tests/test_escalation.py` are scripts with `main()`. Add them to `MANUAL` in `scripts/run_runner_tests.py`, as `test_report.py` is. Do not rewrite them. Then run the `default` group to the end and fix what else it finds, in the files of `touches`. If a fix needs a file outside `touches`, stop and say which.
- `tests/test_long_run.py`, `withheld_repair`: the step is now launched 2 times, not 3. This is the stop rule of step 03b ("no change in the second attempt"). Change only that count, with a comment that names the rule. Keep every other assertion of the test.
- `docs/orchestration.md`: if its example `04-close` describes 3 launches, make it say what the stop rule does now. Change nothing else there.
- Criterion 10: the old runner gives 25 launches, not 23 (case 9 is 4). Criterion 3: 9 changes, 9 of 9. The orchestrator corrected `plan.md`. Record the measured values. They are not open differences now.
- The gate now also runs the `long-run` group.

Orchestrator decision 2 (2026-12-14, after the `default` group ran): `tests/test_target_preflight.py`, `test_a_passing_result_is_used_again_for_equal_inputs`, second run: expect exit 11, not 10. The cause is not the missing declaration (that NOTICE line does not change the exit code). The first run launches `01-a` two times with no change, so the stop rule of step 03b blocks it. The second run then finds the step blocked and exits 11 without a launch. Change only that expected exit code, with a comment that names the rule. Keep the check count (1): it is the point of the test. Then run the `default` and the `long-run` groups to the end, then the whole gate.

## Done when

The gate passes. Record the revision, the commands, the results and each skipped check in this file.

## Resume notes

Attempt 4 (after orchestrator decision 2): done. `tests/test_target_preflight.py` now expects exit 11 in the second run, with a comment for the stop rule. Passed, one command at a time: `tests/test_schedule_replay.py` (bash and `RUNBOOK_DRIVER=pwsh`), `run_runner_tests.py default` (ended with `test_target_preflight.py` OK), `run_runner_tests.py long-run`, `check_context.py`. `records/replay.md` is updated. Skipped: hosted CI; real-ledger numbers of criterion 10 (next: step 20).

Attempt 3 (after the orchestrator decisions):

- Done: `MANUAL` in `scripts/run_runner_tests.py` has the three scripts. `tests/test_long_run.py` `withheld_repair` now expects 2 launches, with a comment for the stop rule of 03b. `docs/orchestration.md` example `04-close` does not state 3 launches (only "attempt 1/3"), so it is unchanged.
- `default` group: all files pass except `test_target_preflight.py`. Run took about 10 minutes.
- Failing command: `python3 scripts/run_runner_tests.py default` (exit 1, `test_a_passing_result_is_used_again_for_equal_inputs`, both shells: `(11, 1) != (10, 1)`). The driver now ends with exit 11 and prints "levels: NOTICE: no test-levels.toml ... The plan head is NOT ACCEPTED by the driver", because the scratch target of that test has no declaration. The test expects exit 10. `tests/test_target_preflight.py` is outside `touches`.
- Not run in this attempt: the `long-run` group (after the change of `withheld_repair`), the full gate, `check_context.py`, the commit of the replay record.
- Observed phase: gate.
- Missing permission or path: `tests/test_target_preflight.py` (fix: give the scratch target a declaration, or expect exit 11). The orchestrator must amend `touches` or decide.
- Next verification: after the amendment, `python3 scripts/run_runner_tests.py long-run`, then the full gate.

Earlier attempt:

The work is written. The gate cannot pass. Evidence is in `plans/archive/test-scheduling/records/replay.md`.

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

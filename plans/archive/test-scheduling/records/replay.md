---
gist: "Read me when: you need the measured numbers of the offline replay of the plan test-scheduling, criteria 1 to 6 and 10, or the open differences."
---

# Replay record: old runner and new runner

The test `tests/test_schedule_replay.py` made these numbers. It uses a fake agent, script steps and fixed inputs. It uses no model and no network.

- Old runner: commit `2791d4af5668` (the commit that added this plan). It has no test levels.
- New runner: commit `7f4cb52d7535` (the base of step 11) with the test file of this step.
- Date of the runs: 2026-12-14. Host: the development laptop (WSL2). Python 3.12, PowerShell 7.

Commands:

```bash
REPLAY_OUT=<file> REPLAY_SUITES=1 python3 tests/test_schedule_replay.py
REPLAY_OUT=<file> REPLAY_SUITES=1 RUNBOOK_DRIVER=pwsh python3 tests/test_schedule_replay.py
```

The target has 8 steps, `regression_every: 4`, and one step (`05-e`) that changes a shared fixture. A counter file records each run of the suite and who started it.

## Summary

| # | Result | Note |
| --- | --- | --- |
| 1 | pass, both shells | |
| 2 | pass, both shells | |
| 3 | pass, both shells | 9 of 9 changes. |
| 4 | pass, both shells | |
| 5 | pass | Bash suites in bash. PowerShell driver suite in PowerShell. |
| 6 | pass, both shells | |
| 10 | pass | Old total 25, new total 14. See "Differences". |

## Criterion 1: fewer runs of the full suite

| Value | Expected | Bash | PowerShell |
| --- | --- | --- | --- |
| Old runner, full command in each gate | 16 | 16 (8 worker, 8 driver) | 16 |
| New runner, full level | 3 | 3 (driver) | 3 |
| New runner, regression level | 2 | 2 (driver) | 2 |

The new runner also ran 16 focused gates (8 by workers, 8 by the driver). The three full runs are: the step `05-e` on its base tree, on its own tree, and the acceptance run.

## Criterion 2: no lost test

The acceptance run had 9 test IDs: 9 passed, 0 failed, 0 skipped, 0 duplicate. It was compared with a full run on the same tree, and with a full run on the plan head of the old runner.

| Comparison | Expected | Bash | PowerShell |
| --- | --- | --- | --- |
| Missing, new duplicate, new skip, new ID | 0 | 0 (`equal: 9 IDs before, 9 IDs after`) in both comparisons | same |

## Criterion 3: stale evidence is found

The control (the acceptance record, unchanged) gave `fresh`. Each of these changes gave `stale`: the tree, the command, the declaration, the level, the result `fail`, the result `timeout`, a skipped test that an earlier record ran, the `exact` flag, an owed contract check. Measured: 9 of 9 in bash and in PowerShell (the shell does not change this check).

## Criterion 4: faults are caught at the planned point

| Case | Expected | Measured (bash and PowerShell) |
| --- | --- | --- |
| Step `05-e` breaks the shared fixture; its focused gate passes | Not merged | Exit 11. `escalation check FAILED`. Status of `05-e` is not `done`. 5 workers launched. |
| Step `02-b` passes its gate and breaks a test of step `01-a` | Found at the next regression checkpoint, merge named | Exit 13 after 4 merges. `CHECKPOINT FAILED: regression ...; first failing merge: 02-b <commit>`. The commit exists. 3 regression runs (the head and 2 bisect runs). |

## Criterion 5: controls stay

Normal commands, with nested replay switched off (`REPLAY_NESTED=1`).

| Command | Bash shell | PowerShell shell |
| --- | --- | --- |
| `python3 scripts/run_runner_tests.py default` | exit 0 (about 10 minutes) | not run |
| `python3 scripts/run_runner_tests.py long-run` | exit 0 in about 130 s | not run |
| `python3 scripts/run_runner_tests.py resume` | exit 0 | not run |
| `bash tests/run.sh` | exit 0 | not run |
| `bash tests/run-pwsh.sh` | not run | exit 0 |
| `RUNBOOK_DRIVER=pwsh python3 tests/test_runbook.py Runbook.test_review_repair_replay` | not run | exit 0 |

I did not remove or skip a test. After the orchestrator decisions, three scripts went into `MANUAL`, `withheld_repair` expects 2 launches (stop rule of step 03b), and `test_target_preflight.py` expects exit 11 in the second run of `test_a_passing_result_is_used_again_for_equal_inputs` (the first run blocks the step by the same stop rule).

## Criterion 6: old plans work

A plan with 4 steps and no declaration ran on both runners. After the removal of hashes, paths and times, the output of the new runner equals the output of the old runner plus one line: `levels: NOTICE: no test-levels.toml at <commit>. The plan head is NOT ACCEPTED by the driver.` Bash: 65 and 66 lines. PowerShell: 69 and 70 lines. `lib/report.py` read the old and the new ledger together and exited 0.

## Criterion 10: no retry that cannot help

Worker launches in the nine cases of step 03b, on both runners (bash and PowerShell gave the same counts):

| Case | Old, table of 03b | Old, measured | New |
| --- | --- | --- | --- |
| Worker says `blocked` three times | 3 | 3 | 1 |
| Worker says `partial`, no commit | 3 | 3 | 1 |
| `partial` with progress, then finish | 2 | 2 | 2 |
| Timeout, no commit | 3 | 3 | 1 |
| Timeout with a commit, then finish | 2 | 2 | 2 |
| `done`, gate fails, repair | 2 | 2 | 2 |
| No change in the second attempt | 3 | 3 | 2 |
| Script step fails, plan unchanged | 3 | 3 | 1 |
| Script step fails, orchestrator amends, step passes | 2 | **4** | 2 |
| Total | 23 | **25** | 14 |

`plans/archive/test-scheduling/tools/retry_stats.py` read a synthetic ledger with each kind of failed attempt (blocked, partial without and with a commit, timeout, under 5 seconds, gate failure). Table 3 gave `attempts not started=4 hours not spent=4.0 merges by a worker lost=1`. This equals the expected count, and the 5 rows of table 1 equal the expected counts.

Not measured: the numbers of the record of 2026-12-14 (17 attempts, 7.2 hours, 0 merges lost). They come from private ledgers of the host. They change when this plan adds ledgers. The tool, and not the value, is tested here.

## Wall time (observation of this host only)

| Run | Old runner | New runner |
| --- | --- | --- |
| Bash | 4.7 s | 8.2 s |
| PowerShell | 18.6 s | 23.0 s |

The suite of the target has 9 tests, and each run took less than a second. So the new runner shows no gain here. It runs more checks (escalation on two trees, regression, acceptance). Both replays ran at the same time on one host, with the shell suites of criterion 5. The times are therefore noisy. They do not show the effect on a long suite. This is not a hosted result.

## Differences from the criteria

The orchestrator corrected `plan.md` after the first attempt. These are measured values, not open differences.

1. **Criterion 10, case 9.** The old runner retries a failing script step 3 times before the orchestrator can amend. Measured: 4 launches. The total is 25 in place of 23. The new total (14) and the merges are as written.
2. **Criterion 3 count.** 9 changes, 9 of 9 gave `stale`.
3. **Criterion 5.** Fixed by the orchestrator decisions: the three scripts are in `MANUAL`, and two test expectations follow the stop rule of step 03b.

## Skipped checks

- The PowerShell shell did not run the `default`, `long-run`, `resume` and `run.sh` suites (they are bash suites).
- Hosted CI was not run. Nothing here is a hosted result.
- The numbers of the real ledgers (criterion 10, record of 2026-12-14) were not re-measured. Next verification: step 20, with the ledgers of the host.

# Verification record: integrated offline replay

Date: 2026-12-08. Step: `06-replay`.

## Revisions

| Item | Revision |
| --- | --- |
| Tested runner (drivers, `lib/`, `scripts/`). **Use this for the pilot and the fleet.** | `111758559dd4bd6ed18d8f2aa50b069b532c7ffe` |
| Replay test and CI change | `dc4ec91fc3996d52e6b5745ecf13e7b938f08a0f` |
| Old runner for the comparison | `169789eacc0dc4e1274d4709eaba33b93d92182f` |
| Template checker for the planner cases | `repo-template` at `11adb408ed5b43cc79aca476c6a4cdb1eac663c9` |

The second commit changes no driver, library or script.

Environment: Linux (WSL2), PowerShell 7.7.1, local run. The new CI steps did not run in CI yet.

## Commands and results

| Command | Result |
| --- | --- |
| `python3 tests/test_long_run.py` | 12 tests, OK, 112 s |
| `env TEMPLATE_REPO=<repo-template clone> python3 tests/test_long_run.py` | 12 tests, OK, 110 s |
| `python3 tests/test_target_preflight.py` | 24 tests, OK, 53 s |
| `python3 tests/test_explain_batch.py` | 15 tests, OK |
| `python3 tests/test_resume_amendment.py` | 46 tests, OK, 117 s |
| `python3 tests/test_runbook.py` | 5 tests, OK |
| `python3 tests/test_report.py` | PASS |
| `python3 tests/test_fanout.py` | 13 tests, OK |
| `bash tests/run.sh` | PASS |
| `bash tests/run-pwsh.sh` | PASS (PowerShell) |
| `python3 tests/test_check_records.py` | 17 tests, OK |
| `python3 tests/test_secret_guard.py` | 21 tests, OK |

The times are observations of one machine. They are not limits.

The run with `TEMPLATE_REPO` was before one added assertion in the old PowerShell case. The run without it was after.

## The replay

The test builds a scratch Git target with a fake worker. It has `jobs` = 2 and the default of 3 attempts. The plan has these steps:

- `01-api` and `02-web`: two independent writers.
- `03-glossary`: its scope does not have the source file `terms.csv`.
- `04-close`: the final audit. Its gate is `python3 tools/gate.py close`.

The events are the same for each runner:

1. The two writers merge. The worker of `03-glossary` commits proposed rows. Then `kill -9` stops the driver and all its children.
2. The orchestrator adds `terms.csv` to the scope. The loop starts again with a different worker identity (`worker-b`, agent `codex`).
3. The audit finds that the route `home` has no help text. The closing gate fails.
4. The orchestrator adds the repair step `03b-help` and puts it before `04-close`.
5. The plan finishes. The test runs the original closing gate on the final tree.

`kill -9` and the step changes stand for a run of several days. The test does not wait.

The recovery is different, because the old runner has no reconcile command:

- Integrated runner: `--reconcile` (`-Reconcile`) for `03-glossary`, then for `04-close` with `--verify-only`.
- Old runner: after the step is `blocked`, remove its worktree, branch, base record and attempt count. Set `pending` and run again.

## Before and after

Both runners finish 5 steps. So 5 is the denominator for each "per merged step" value.

| Count | Old, bash | Integrated, bash | Integrated, PowerShell |
| --- | --- | --- | --- |
| Fake worker launches | 12 | 6 | 6 |
| Launches per merged step | 2.4 | 1.2 | 1.2 |
| Repeated stale launches | 5 (3 + 2) | 0 | 0 |
| Driver gate runs | 11 | 6 | 6 |
| Verified merges | 5 | 5 | 5 |
| New repair steps | 1 | 1 | 1 |
| Saved partial commit is in the final plan branch | no | yes | yes |
| Closing gate text is unchanged and passes | yes | yes | yes |
| Observed time | 3.7 s | 3.3 s | 14.2 s |

- The stale cases save 5 launches: 3 on `03-glossary` and 2 on `04-close`.
- The resumed worker of `03-glossary` used the saved rows again.
- `04-close` finished with no new launch. The driver ran its gate on the reconciled work.
- The old PowerShell driver at `169789e` cannot run this case. It stops with "call depth overflow" before any worker. So there is no old PowerShell count. See [step 00b](../steps/00b-pwsh-baseline.md).

Limits of the comparison: the fake worker is deterministic, and no person stops the old runner before its attempt limit. An alert orchestrator can use fewer launches with the old runner, or copy the partial commit by hand. These counts do not predict the saving on a production plan.

## Failures cannot look successful

| Case | Drivers | Result |
| --- | --- | --- |
| Repair withheld | both | Exit 11 on each later run. `04-close` is `blocked` after 3 launches. No merge. No `ALL STEPS DONE`. |
| Gate timeout | both | Exit 11. Step `blocked`. The record has `gate_timeout`. A restart also exits 11. |
| Worker timeout | both | Exit 11. The record has `worker_timeout`. No merge. |
| Merge conflict (unmerged step) | both | Exit 10 after one batch. Gate `pass`, stage `merge`, not merged. |
| PowerShell suite with no `pwsh` | none | `tests/run-pwsh.sh` prints `NOT RUN` and **exits 0**. |

The last case needs a guard. The step gate and CI run `command -v pwsh` first. `tests/test_long_run.py` fails, and does not skip, if `pwsh` or the old revision is absent. `tests/test_target_preflight.py` still skips its PowerShell cases without `pwsh`. Do not use its exit code alone as proof for PowerShell.

## Planner workflow

Each case ran through both drivers. The target has a latent conflict: `02-b` and `03-c` write one file and become ready together after `01-a`. The picker preview shows only `01-a`, so it cannot find the conflict.

| Target | Manual `plan_preflight.py` | Driver | Worker launches |
| --- | --- | --- | --- |
| With checker, conflict | exit 1 | `PREFLIGHT FAILED`, exit 11 | 0 |
| With checker, corrected | exit 0 | `preflight: passed at plan commit`, exit 0 | 3 |
| No checker (legacy) | not available | `The plan is NOT CHECKED`, exit 0 | 3 |

These results are the same with the pinned template checker and with the stand-in. CI uses the stand-in, because it has no clone of the template.

The legacy target ran the conflicting pair without a check. It stays outstanding in fleet coverage.

## Observation for the orchestrator

The two drivers keep gate output in different places. `ralph-looper` puts stdout and stderr in `logs/gate-<step>.out`. `ralph-looper.ps1` puts stderr in `logs/gate-<step>.out.err`. In the replay, the `.out` file of PowerShell was empty and the audit message was in `.out.err`. The failure message of the driver names only the `.out` file. This step did not change the drivers. A small follow-up can correct it before the pilot, or the pilot can tell operators to read both files.

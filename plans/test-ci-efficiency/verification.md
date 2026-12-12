# Verification

## Coverage and ownership

The workflow retains `controls`, `check` and `runner-tests` as required job
names. Controls owns context and both distinct secret scans. Check owns full
plan preflight. The aggregate requires explicit success of controls, check,
runner-python and runner-mixed. It runs even when a producer fails.

The Python inventory on this revision assigns each file once:

| Group | Files |
| --- | --- |
| long-run | `test_explain_batch.py`, `test_long_run.py`, `test_runbook.py` |
| resume | `test_check_records.py`, `test_resume_amendment.py`, `test_review_cycle.py`, `test_secret_guard.py` |
| default | `test_fanout.py`, `test_plan_preflight.py`, `test_prit_ci.py`, `test_report.py`, `test_runner_inventory.py`, `test_target_preflight.py` |

The mixed job also runs both shell suites. The long-run job runs the review
replay again with PowerShell. Shell suites and Python tests check distinct
layers, and Bash and PowerShell check distinct adapters. Their overlap is
intentional. The inventory test checks exact coverage, new file placement,
missing and duplicate entries, empty groups and failure routing.

`Runbook.test_review_repair_replay` owns the assertions from the retired
`Runbook.test_defect_amendment_and_recovery`. It checks setup and launch,
initial closing status and launch count, failing evidence, amendment,
validation, early refusal, post-resume status and count, and final status and
count. The documented block exit and ordered output checks, real closing gate,
review restart and stale-head checks remain. Planner and wait cases stay
separate. See [step 01](steps/01-reuse-replay.md) for the detailed map.

The merge helper requires the current PR head and current base ancestry. It
requires the latest matching workflow attempt and each named job to succeed.
Missing, stale, malformed, skipped and failed evidence blocks the merge.
The helper rechecks the head, base and attempt before the SHA-guarded merge.
Controls, action pins, secret checks, plan preflight, scope and gate checks
remain in force. See [step 03](steps/03-merge-evidence.md).

## Local full run

On 2026-12-12, revision `073c7d9f33e0cd4cf12e33392673363b26065ae1`
passed all three workflow runner paths in parallel on a local Linux host.
Each path used a new scratch directory under `/dev/shm`, set as `TMPDIR`,
because a sandbox marker under `/tmp` changes Git discovery. PowerShell was
on `PATH` and `POWERSHELL_TELEMETRY_OPTOUT=1`. Tests used fake agents and
local fixtures. All paths exited 0; no test skip was reported.

| Path | Commands in order | Wall seconds |
| --- | --- | ---: |
| long-run | `python3 scripts/run_runner_tests.py long-run`; `RUNBOOK_DRIVER=pwsh python3 tests/test_runbook.py Runbook.test_review_repair_replay` | 221.24 |
| resume | `python3 scripts/run_runner_tests.py resume` | 224.11 |
| mixed | `bash tests/run.sh`; `command -v pwsh && bash tests/run-pwsh.sh`; `python3 scripts/run_runner_tests.py default` | 193.33 |

The explicit PowerShell replay passed one test in 21.337 seconds. The mixed
path passed both shell suites. These wall times include concurrent load and
are not comparable to the hosted baseline. `python3 scripts/check_links.py`
also passed locally on 2026-12-12. The step gate passed on that date:
`python3 scripts/check_context.py && python3 scripts/plan_preflight.py --all && python3 tests/test_runner_inventory.py && python3 tests/test_prit_ci.py`.

## Measurements and limits

The [baseline](baseline.md) records a 492-second PR runner job and a
441-second push runner job on the same archived head on GitHub-hosted Ubuntu.
They are separate observations, not a paired comparison. The long-run,
resume and target-preflight steps took 147, 143 and 71 seconds in that PR.
Step 01 recorded one local gate run before and after its replay change: 32.96
and 29.34 seconds. Those observations include both driver paths and are not
hosted CI results.

The new critical path is the slowest of the parallel runner jobs, subject to
runner startup and controls and preflight dependencies. The replay remains
in the long-run job. No hosted result for this revision is available here.
Measure a current hosted PR run and record the exact head, attempt, job
results and durations before the merge decision. Do not infer a hosted speedup
from local measurements or reuse evidence from a different candidate.

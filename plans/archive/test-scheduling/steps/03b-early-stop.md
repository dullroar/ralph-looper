---
id: 03b-early-stop
status: done
depends_on: [03-evidence]
touches:
  - ralph-looper
  - ralph-looper.ps1
  - lib/retry.py
  - lib/usage.py
  - lib/report.py
  - tests/test_retry_policy.py
  - tests/test_report.py
  - tests/fake-agent.sh
  - tests/run.sh
  - tests/run-pwsh.sh
lane: none
gate: python3 tests/test_retry_policy.py && python3 tests/test_report.py && bash tests/run.sh && command -v pwsh && bash tests/run-pwsh.sh && python3 scripts/check_context.py
claimed_by: claude claude-sonnet-5-5
claimed_at: "2026-12-14T23:36:21Z"
evidence: gate passed 2026-12-14 (driver-verified)
---

# Stop a retry that cannot help and tell the orchestrator at once

## Change

Implement the section "Stop rules for retries" of the [design](../design.md). The numbers behind each rule are in the [findings](../evidence.md#retries).

Write `lib/retry.py` for the decision. Both drivers call it after a failed attempt, in one commit.

- Input: the last `STEP-RESULT` line of the worker output (`done`, `partial`, `blocked` or none), the worker timeout flag, the route, the tree of the step worktree before and after the attempt (`lib/evidence.py tree`), the tree of the last failed attempt, and the plan commit of this and of the last failed attempt.
- Output: `retry` or `stop`, and one reason word: `worker-blocked`, `no-progress`, `timeout-no-progress`, `unchanged-repeat` or `script-unchanged`.
- On `stop` the driver does what it does today after the last attempt, but now: it commits `status: blocked` on the plan branch with the reason in the commit message, writes the outcome record with the disposition `escalated` and the reason, prints `NEEDS ORCHESTRATOR: <step>: <reason> (see Resume notes and logs/gate-<step>.out)`, and continues independent steps. The run ends with exit 11, as today. The attempt counter does not change.
- On `retry` the driver behaves as today, up to `max_attempts`.
- A worker's word can stop its step. It can never pass it. A `done` line changes nothing: the gate decides.
- `lib/report.py` counts escalated steps by reason, and the attempts by attempt number with their merges.
- Add the capability word `early-stop`.

Extend `tests/fake-agent.sh` so that a test can make it print `partial` or `blocked`, sleep past the timeout, and commit or not. Test both driver entry points, each rule with a clean control:

| Case | Worker launches by the old driver | By the new driver |
| --- | --- | --- |
| The worker says `blocked` three times | 3 | 1 |
| The worker says `partial` and commits nothing | 3 | 1 |
| The worker says `partial`, commits progress, then finishes | 2 | 2 |
| The worker reaches the timeout and commits nothing | 3 | 1 |
| The worker reaches the timeout with a commit, then finishes | 2 | 2 |
| The worker says `done`, the gate fails, the next attempt repairs it | 2 | 2 |
| The worker changes nothing in the second attempt | 3 | 2 |
| A script step fails and the plan commit does not change | 3 | 1 |
| A script step fails, the orchestrator amends the plan, the step passes | 2 | 2 |

Also test a restart after `kill -9` between the failed attempt and the decision, and an old ledger without the new field.

## Do not change

The gate still decides if a step is done. `max_attempts` keeps its meaning as the upper limit. How the orchestrator reopens a blocked step. The gate.

## Done when

The gate passes. Record the revision, the commands, the results and each skipped check in this file.

## Resume notes

Work is complete for this step. The gate passes. The driver records the verified status.

### What was built

- `lib/retry.py`: `word`, `decide`, `failed`, `pending`, `settle`, `last`, `forget`. The decision is a pure function. `failed` saves it in `$WORK/retry/<step>.pending` before the driver applies it. `settle` keeps the tree and plan commit of the failed attempt in `$WORK/retry/<step>.last` for the next decision. `forget` runs after a merge.
- Both drivers: measure the tree before and after the worker (`lib/evidence.py tree`), call `retry.py failed` after each failed attempt, write the outcome record (`escalated` and `reason` on a stop), block the step with the reason in the commit message, print the `NEEDS ORCHESTRATOR` line. At the start of a step they apply a saved decision that a kill left behind. Capability word `early-stop`.
- `lib/usage.py`: `--reason`. `lib/report.py`: `escalated` (by reason) and `attempts_by_number` in JSON, and two more tables in md and tsv.
- `tests/fake-agent.sh`: `FAKE_SEQ` and `FAKE_SEQ_<STEP>`. `tests/test_retry_policy.py`: unit tests, and the nine cases of the table, with controls, for both drivers. `tests/run.sh` and `tests/run-pwsh.sh` run a smoke subset (`--only smoke`) and check the new capability word.

### Decisions to check

- On a stop the attempt counter is incremented as for any attempt (it equals the number of launches). I read "does not change" as: no jump to `max_attempts`.
- The script rule stops when there is no earlier failed attempt, or when its plan commit equals the plan commit of this attempt. A script step fails once and stops. After the orchestrator amends the plan and resets the step, the next failure retries one time (the plan commit differs from the last failed attempt), then stops.
- The rule "`partial` with new content: retry one time" is bounded by `max_attempts` only. `retry.py` gets no earlier result word, so it cannot count a second `partial`. Step 16 looks at the counts again.
- A kill between saving the decision and writing the outcome record leaves no outcome record. The report shows that launch as incomplete. The decision itself is applied after the restart (tested). A second outcome record would break the rule that an attempt id has one outcome.

### Regression tests outside `touches` that now fail (amendment needed)

The stop rules change what these tests assume. They are not in the gate of this step and I did not edit them. The orchestrator must amend them (the owner of step 10 or 11, or a new step), then run `python3 scripts/run_runner_tests.py default`, `... long-run` and `... resume`.

- Failing command: `python3 scripts/run_runner_tests.py default` (exit 1), `tests/test_target_preflight.py`, `test_a_passing_result_is_used_again_for_equal_inputs` (bash and PowerShell). The step `01-a` has `gate: false`. The worker writes nothing new in attempt 2, so the driver stops with `unchanged-repeat` and the run ends with exit 11, not 10. The test needs a worker that changes the tree in each attempt, or exit 11.
- Failing command: `python3 tests/test_long_run.py`, `test_withheld_repair_fails_bash` and `_pwsh`. `04-close` now has 2 launches (`unchanged-repeat`), not 3.
- Failing command: `python3 tests/test_runbook.py`, `test_review_repair_replay`. `04-close` is a `script` step with `run: true`. It fails once and now stops with `script-unchanged`, so its status is `blocked`, not `pending`. `docs/orchestration.md` (the example and its text "This prevents an unchanged repeat") needs the reopen flow of "A blocked step".
- Not run: `python3 scripts/run_runner_tests.py long-run` as a group (I ran `test_long_run.py` and `test_runbook.py` alone). `test_resume_amendment.py` passes (48 tests).
- Docs that name the capability words and the exit codes (`docs/routing.md`, `README.md`, the guides) are for step 10.

### Evidence

- Working revision: the commit of this step on branch `step/test-scheduling/03b-early-stop`.
- Commands that passed: `python3 tests/test_retry_policy.py` (unit tests, bash driver cases, PowerShell driver cases), `python3 tests/test_report.py`, `bash tests/run.sh`, `command -v pwsh`, `bash tests/run-pwsh.sh`, `python3 scripts/check_context.py`. Also `python3 tests/test_resume_amendment.py`, `python3 tests/test_runner_inventory.py`, and the default group except `test_target_preflight.py`.
- Launches with the new driver: blocked 1, partial and no commit 1, partial with progress then finish 2, timeout and no commit 1, timeout with commit then finish 2, repair 2, no change in attempt 2: 2, script unchanged 1, script amended 2 (and 3 when the amended step fails again). The old driver launched 3, 3, 2, 3, 2, 2, 3, 3, 2 in the same cases (the table of the step).
- Skipped checks: none in the gate. Remaining risk: the three regression tests above.

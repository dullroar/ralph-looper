---
id: 03b-early-stop
status: pending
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
claimed_by: ""
claimed_at: ""
evidence: ""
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

(none)

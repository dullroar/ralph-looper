---
id: 03-attempt-results
status: pending
depends_on: [00b-pwsh-baseline]
touches:
  - lib/usage.py
  - lib/report.py
  - ralph-looper
  - ralph-looper.ps1
  - tests/test_report.py
  - tests/run.sh
  - tests/run-pwsh.sh
lane: none
gate: python3 tests/test_report.py && bash tests/run.sh && command -v pwsh && bash tests/run-pwsh.sh
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Record why an attempt ended and what it merged

## Change

Read `lib/usage.py`, `lib/report.py` and both driver paths from executor launch through merge. Bash currently prints the executor’s `rc` on a gate failure. Both drivers can emit a passing gate record before a later scope, secret or merge check fails. Report the driver-observed stage and actual gate exit or timeout separately from the worker exit.

Append small runtime outcome records with an attempt identity that survives restarts, reopened steps and reused attempt numbers. Correlate the model or script call, route, elapsed time, gate outcome and final disposition. Cover command failure, timeout, changed contract keys, scope rejection, secret guard, merge conflict and verified merge. Distinguish operator wait and unavailable route from a worker launch. Leave unknown facts unknown after an interruption. Keep report output free of log bodies, prompts, file contents and local paths.

In this commit, make the existing report ignore the new terminal record as a launch. Add a regression that compares a legacy report with the same ledger plus terminal events. The report step will add the new measures. Preserve parallel writers and partial-run recovery.

Drive a nonzero gate, a timeout and a pass-then-scope failure through each real driver with a fake executor. Assert the stage, exit code, unique attempt identity and absence of a merge. Keep current guard behavior. Record a merge only after Git confirms it.

## Done when

The gate passes and the step records the commands, results and revision. Keep the gate and scope from the plan branch.

## Resume notes

(none)

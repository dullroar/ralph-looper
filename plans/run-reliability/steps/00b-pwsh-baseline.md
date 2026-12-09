---
id: 00b-pwsh-baseline
status: pending
depends_on: []
touches:
  - ralph-looper.ps1
  - tests/run-pwsh.sh
  - tests/run.sh
lane: none
gate: command -v pwsh && bash tests/run-pwsh.sh && bash tests/run.sh
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Make the PowerShell driver pass its existing test

## Change

This is a repair step. The orchestrator added it after a baseline check on 2026-12-08. Steps 03, 04, 04b, 04c and 06 run `tests/run-pwsh.sh` in their gates. That test has never passed. At `main` revision `3978260`, with PowerShell 7.7.1, it fails in case 1.

The orchestrator found two defects:

1. `ralph-looper.ps1` line 52 is `function Git { & git @args; }`. PowerShell command names are not case sensitive, so `git` calls the function `Git` again. The result is "The script failed due to call depth overflow". A fix that worked: `& (Get-Command git -CommandType Application | Select-Object -First 1) @args`.
2. With that fix, case 1 runs, but each batch prints `01-agent has no step file at the plan commit <sha>`. The stall breaker stops the driver with exit 11 and the test expects 12. Find the cause. Compare with the bash driver, which passes the same scenario in `tests/run.sh`.

More defects can follow. Fix the PowerShell driver until `tests/run-pwsh.sh` passes all its cases. The bash driver is the reference for behavior. Do not change `ralph-looper` (bash). Change `tests/run-pwsh.sh` only to correct a defect in the test itself, never to weaken an expected result. Record each defect, its cause and the fix in the evidence.

Run `bash tests/run-pwsh.sh` and `bash tests/run.sh`. Record their wall time. Later steps use this time to size the gate load.

Orchestrator amendment, 2026-12-08: the launch environment sets `AGENT_CMD_CLAUDE`, and the driver passes it to the gate. Both shell suites must remove inherited `AGENT_CMD_*` and `LOCAL_AGENT_CMD` before they start a driver, so `tests/run.sh` is now in `touches`. The orchestrator added that line on the step branch. Verify it and run the exact gate.

## Done when

The gate passes and the step records the commands, results and revision. Keep the gate and scope from the plan branch.

## Resume notes

(none)

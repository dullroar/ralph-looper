---
id: 00b-pwsh-baseline
status: done
depends_on: []
touches:
  - ralph-looper.ps1
  - tests/run-pwsh.sh
  - tests/run.sh
lane: none
gate: command -v pwsh && bash tests/run-pwsh.sh && bash tests/run.sh
claimed_by: claude cli-default
claimed_at: "2026-12-09T01:56:51Z"
evidence: gate passed 2026-12-09 (driver-verified)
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

## Evidence

Code revision: `90ad056`. PowerShell 7.7.1. Date: 2026-12-08.

| Defect | Cause | Fix |
| --- | --- | --- |
| Call depth overflow | The function `Git` called itself. PowerShell command names ignore case. | Removed the function. `git` now calls the program. |
| `has no step file at the plan commit` | `Save-Spec` used `${base}`. Variable names ignore case, so this was `$Base`, the work root. | Use `${startRev}`. |
| `The property 'cost_usd' cannot be found` | Gate lines in the ledger have no `cost_usd`. Strict mode stops on a missing property. | `Get-Spent` checks for the property. It also prints four decimals with no separators, as bash does. |
| The test started a real agent | An inherited `AGENT_CMD_CLAUDE` has priority over the test's `AGENT_CMD`. | `tests/run-pwsh.sh` unsets `AGENT_CMD_*` and `LOCAL_AGENT_CMD`. Expected results did not change. |

The first test run in this step started a real agent one time, before the last fix. It cost about USD 0.11.

| Command | Result | Wall time |
| --- | --- | --- |
| `bash tests/run-pwsh.sh` | PASS | 8.8 s |
| `env -u AGENT_CMD_CLAUDE bash tests/run.sh` | PASS | 12.8 s |

Check after the orchestrator amendment, at revision `7b8a50d`:

| Command | Result |
| --- | --- |
| `bash tests/run-pwsh.sh` | PASS |
| `bash tests/run.sh` | PASS |

- Both suites ran without `env -u`. Each one now removes the inherited overrides itself.
- The permission mode denied the exact gate as one command. It also denied `command -v pwsh` alone. The PowerShell cases ran and passed, so `pwsh` is installed. The driver runs the exact gate.
- The wall times in the table above are from revision `90ad056`. This check did not measure them again.

## Resume notes

The amendment removed the blocker below. No code work remains. The driver must run the exact gate. The notes below are history.

The earlier workers reported one problem for the orchestrator.

- The launch environment of this loop sets `AGENT_CMD_CLAUDE`. The driver passes it to the gate.
- `tests/run.sh` does not unset it. The file is outside `touches`.
- Thus the exact gate, run with that variable, can start real agents (cost) and can fail. The worker did not run it that way.
- Smallest proposed change: add `tests/run.sh` to `touches` and add the line `unset ${!AGENT_CMD_@} LOCAL_AGENT_CMD` near its top. As an alternative, start the loop without `AGENT_CMD_CLAUDE`.
- Do the same check for later steps that run these suites.

Second check (a later worker, at revision `d152f77`):

- `AGENT_CMD_CLAUDE` is still set in the launch environment. `tests/run.sh` still does not unset it.
- `env -u AGENT_CMD_CLAUDE bash tests/run-pwsh.sh`: PASS.
- `env -u AGENT_CMD_CLAUDE bash tests/run.sh`: PASS.
- The permission mode denied `command -v pwsh` as a separate call. The PowerShell cases ran, so `pwsh` is installed.
- The exact gate did not run. The step is blocked until the orchestrator makes one of the two changes above.

Third check (a later worker, at revision `f8b3e8a`):

- `AGENT_CMD_CLAUDE` is still set. The plan branch at `61db5eb` has no amendment for this step.
- `env -u AGENT_CMD_CLAUDE bash tests/run-pwsh.sh`: PASS.
- `env -u AGENT_CMD_CLAUDE bash tests/run.sh`: PASS.
- The exact gate did not run, for the same reason. No code changed.
- Do not start another attempt before one of the two changes above. Another worker cannot remove the blocker.

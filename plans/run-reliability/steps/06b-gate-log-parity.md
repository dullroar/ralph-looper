---
id: 06b-gate-log-parity
status: done
depends_on: [06-replay]
touches:
  - ralph-looper.ps1
  - tests/run-pwsh.sh
lane: none
gate: command -v pwsh && bash tests/run-pwsh.sh && bash tests/run.sh && python3 tests/test_long_run.py && python3 tests/test_target_preflight.py
claimed_by: claude cli-default
claimed_at: "2026-12-09T03:26:03Z"
evidence: gate passed 2026-12-09 (driver-verified)
---

# Keep all gate output in one log in the PowerShell driver

## Change

This is a follow-up step. The orchestrator added it after the review of step 06. See "Observation for the orchestrator" in [the verification record](../records/verification.md).

`ralph-looper` (bash) writes the stdout and stderr of a gate to `logs/gate-<step>.out`. `ralph-looper.ps1` writes stderr to `logs/gate-<step>.out.err`. Its failure message names only the `.out` file. In the replay, the `.out` file was empty and the audit message was in the `.out.err` file. An orchestrator that reads only the named file sees no diagnostic.

Make the PowerShell driver put the gate stderr into `logs/gate-<step>.out`, after the stdout, as the bash driver does. Keep the gate exit code, the timeout behavior and the outcome records unchanged. Do not change `ralph-looper` (bash). Do not change the scope, script or worker logs unless the same defect is there; record any other difference that you find, but do not fix it in this step.

Add a case to `tests/run-pwsh.sh`: a gate that writes a marker only to stderr and fails. Assert that `logs/gate-<step>.out` contains the marker. Prove that the case fails on the driver before your change.

The pilot and the fleet use the tested runner at `111758559dd4bd6ed18d8f2aa50b069b532c7ffe`. This step does not change that runner. Step 11 reads the final runner.

## Done when

The gate passes and the step records the commands, results and revision. Keep the gate and scope from the plan branch.

## Evidence

Code and test revision: `6075fec`. Date: 2026-12-08.

`Test-Gate` in `ralph-looper.ps1` now appends the gate stderr to `logs/gate-<step>.out`, after the stdout. It then deletes `logs/gate-<step>.out.err`. Section 4 of `tests/run-pwsh.sh` checks the content, the order, the exit code and the outcome record.

| Command | Result |
| --- | --- |
| `bash tests/run-pwsh.sh` (new case, driver before the change) | Failed as expected: `gate stderr is not in the gate log` |
| `bash tests/run-pwsh.sh` | `PASS (PowerShell)` |
| `bash tests/run.sh` | `PASS` |
| `python3 tests/test_long_run.py` | 12 tests, `OK` |
| `python3 tests/test_target_preflight.py` | 24 tests, `OK` |

Each command ran alone. The permission mode denied the joined gate command and `command -v pwsh`. The PowerShell suite did not print `NOT RUN`, so `pwsh` was present. The driver runs the exact gate.

Other differences and observations (not changed in this step):

- The bash driver mixes gate stdout and stderr in the order of the writes. The PowerShell driver puts all stderr after all stdout.
- Script and worker logs keep stderr in a separate `.err` file in both drivers. This is not the same defect.
- A comment in `tests/test_long_run.py` still says that the PowerShell driver puts gate stderr in `.out.err`. The test still passes, because it reads `gate-04-close.out*`. The file is outside `touches`.
- The observation in [the verification record](../records/verification.md) describes the driver before this change.

## Resume notes

No work remains.

---
id: 04-driver-evidence
status: pending
depends_on: [03-evidence, 03b-early-stop]
touches:
  - ralph-looper
  - ralph-looper.ps1
  - lib/usage.py
  - lib/report.py
  - tests/test_driver_evidence.py
  - tests/test_report.py
  - tests/run.sh
  - tests/run-pwsh.sh
lane: none
gate: python3 tests/test_driver_evidence.py && python3 tests/test_report.py && bash tests/run.sh && command -v pwsh && bash tests/run-pwsh.sh && python3 scripts/check_context.py
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Record each driver gate and report the evidence status

## Change

Change both drivers in one commit. Keep them equal in behavior.

- Before the driver gate, take the tree of the step worktree with `lib/evidence.py tree`. After the gate, write one evidence record of kind `gate` and level `focused`: commit, tree, the digest of the gate text, exit code, duration in milliseconds, timeout flag, batch peers, load average, platform and attempt identity.
- After the commit of the step, compare the checked tree with the committed tree. If more than the step file differs, write `exact: false` with the paths. Do not fail the attempt for this in this step. Report it in the result line.
- Write the step evidence as `gate passed <date> at tree <12 hex> (driver-verified)`. Find each reader of the old text in this repository first (`lib/fanout.py`, `lib/report.py`, the tests, the plan checks) and keep them correct.
- Add the gate duration to the gate line and the outcome line of the usage ledger. Old lines without the field stay valid. `lib/report.py` prints the gate time for each route when the field is there.
- Add the read-only mode `--evidence` (`-Evidence`). It prints the report of `lib/evidence.py status`. It starts no worker and runs no gate.
- Add the capability word `evidence-records`.

Test both driver entry points in scratch repositories with a fake agent: a pass, a failed gate, a gate timeout, a gate that changes a tracked file, a script step, an operator step and a restart after `kill -9`. Count the records. Remove inherited `AGENT_CMD_*` and `LOCAL_AGENT_CMD` variables before a test starts a driver.

## Do not change

The order of the driver checks: contract, gate, scope, secret guard, merge. The exit codes. The gate.

## Done when

The gate passes. Record the revision, the commands, the results and each skipped check in this file.

## Resume notes

(none)

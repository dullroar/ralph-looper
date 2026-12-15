---
id: 07-exclusive
status: done
depends_on: [06-driver-checkpoints]
touches:
  - ralph-looper
  - ralph-looper.ps1
  - lib/checkpoint.py
  - lib/levels.py
  - tests/test_exclusive.py
  - tests/test_levels.py
  - tests/run.sh
  - tests/run-pwsh.sh
lane: none
gate: python3 tests/test_exclusive.py && python3 tests/test_levels.py && bash tests/run.sh && command -v pwsh && bash tests/run-pwsh.sh && python3 scripts/check_context.py
claimed_by: claude claude-sonnet-5-5
claimed_at: "2026-12-15T01:26:38Z"
evidence: gate passed 2026-12-15 (driver-verified)
---

# Keep timed tests away from other load

## Change

Implement the section "Concurrency and timed tests" of the [design](../design.md) in both drivers.

- A level with `exclusive = true` runs under a lock for the host: `exclusive.lock` in the runtime root (`RALPH_WORK`). Record the wait for the lock, the load average and the batch peers in the evidence record. A killed driver must free the lock.
- An owed level that is exclusive runs after the other steps of the batch finish, not beside them.
- Before dispatch, compare each step gate with the commands of the exclusive levels. With `jobs` more than 1, a gate that has such a command stops the run with exit 11 and a message that names the step, the command and the correction: move the command to a level. Put this check in `lib/levels.py`, so that the copied plan checker of the fleet does not change.
- Give the planner a measure: `--check LEVEL` prints the duration of each command. The guide step uses it for "alone" and "under load".

Test with two drivers on two scratch targets that start an exclusive check at the same time: the records must show no overlap. Test a killed holder, a fan-out wave of two children (`lib/fanout.py run --jobs 2`) and the refusal before dispatch, each with a clean control.


Worker note (orchestrator, 2026-12-14): `pwsh` 7.7.1 is on the path of this run. Check it with `which pwsh` or `pwsh --version`, not with `command -v pwsh`: the builtin `command` is not on the agent allowlist, and a compound command that contains it is refused as a whole. The driver runs the gate, `command -v pwsh` included.

## Do not change

`lane` keeps its meaning. A step gate that is not exclusive runs as today. The gate.

## Done when

The gate passes. Record the revision, the commands, the results and each skipped check in this file.

## Resume notes

Work done on base revision `32b1c17`. All parts of the gate passed in this worktree: `python3 tests/test_exclusive.py` (5 tests, both drivers, 63 s), `python3 tests/test_levels.py` (60 tests), `bash tests/run.sh` (PASS), `which pwsh` (found, 7.7.1), `bash tests/run-pwsh.sh` (PASS), `python3 scripts/check_context.py` (ok). Also run and passed: `tests/test_escalation.py`, `tests/test_checkpoint.py`, `tests/test_driver_evidence.py`, `tests/test_runner_inventory.py`.

Design of the change:

- `lib/levels.py`: `HostLock` (flock on `exclusive.lock` in the runtime root, the parent of the parent of the work directory; the descriptor is not inherited, so kill -9 frees it), `gate_clashes`, and the command `exclusive-gates REPO COMMIT PLAN`. The drivers call it before dispatch when `jobs` is more than 1. A refusal prints the step, the command and the correction, and the run exits 11. A done, script or operator step is not checked.
- `lib/checkpoint.py`: checkpoint, acceptance and `--check` runs of an exclusive level take the lock and record `exclusive`, `lock_wait_ms` and `load1`. `--check` prints the time of each command, the total and the load average. New mode `escalate`: it runs `lib/usage.py --escalate` (same arguments). If the owed level is exclusive, it waits for the batch peers (marker `WORK/batch/<step>.done` or `.xwait`), then takes the lock. It adds `exclusive`, `lock_wait_ms` and `peer_wait_ms` to the escalation records by wrapping `evidence.write_record` in process. This kept `lib/usage.py` and `lib/evidence.py` unchanged, because they are outside `touches`.
- `ralph-looper`, `ralph-looper.ps1`: call `checkpoint.py escalate`; write the batch markers; the refusal check; new capability word `exclusive-checks`.
- `tests/run.sh`, `tests/run-pwsh.sh`: the capability list.

Skipped or open (for the orchestrator):

- Check: `python3 tests/test_fanout.py`. It fails 8 tests at the base revision (and here): `lib/fanout.py` `EVIDENCE` needs `gate passed DATE (driver-verified)`, but the driver writes `gate passed DATE at tree T (driver-verified)` since step 04. `lib/fanout.py` is not in `touches`. Remaining risk: a fan-out wave reports `stopped` for a finished child. Next verification: step 08-contracts (it changes `lib/fanout.py`). The fan-out case of `tests/test_exclusive.py` reads the child exit code and the plan branch, not the `fanout.py` verdict, so it does not depend on this.
- Risk for the plan itself: the gates of the steps 08 to 20 of this plan contain `bash tests/run.sh` and `command -v pwsh && bash tests/run-pwsh.sh`. These are commands of the exclusive `full` level of `test-levels.toml`. A runner that has this step refuses such gates with `jobs` 2 (exit 11). The plan runs on the stable runner, so it is not affected now. Do not start this plan with the new runner and `jobs: 2` before the gates change.

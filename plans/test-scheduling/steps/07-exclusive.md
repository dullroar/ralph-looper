---
id: 07-exclusive
status: pending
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
claimed_by: ""
claimed_at: ""
evidence: ""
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

(none)

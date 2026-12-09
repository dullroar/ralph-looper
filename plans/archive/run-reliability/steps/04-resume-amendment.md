---
id: 04-resume-amendment
status: done
depends_on: [02-explain-batch, 03-attempt-results]
touches:
  - ralph-looper
  - ralph-looper.ps1
  - lib/pick_step.py
  - tests/run.sh
  - tests/run-pwsh.sh
  - tests/test_resume_amendment.py
  - lib/resume_step.py
lane: none
gate: python3 tests/test_resume_amendment.py && bash tests/run.sh && command -v pwsh && bash tests/run-pwsh.sh
claimed_by: claude cli-default
claimed_at: "2026-12-09T02:11:02Z"
evidence: gate passed 2026-12-09 (driver-verified)
---

# Detect an amended step before redispatch

## Change

Use the saved step base, step head and committed plan head. Before dispatching a retained worktree, compare the step’s authoritative fields and current eligibility, including dependencies and lane constraints. Queue independent eligible work. A sibling merge with an unchanged eligible step contract must resume normally. If the contract changed, emit the reason and both revisions, retain work and withhold that step without using a worker attempt or spinning. Use existing blocked/wait exit semantics and distinguish an amendment from an operator gate.

Test a retained worktree from the previous driver, changed scope, a new unsatisfied dependency, a lane conflict and an unrelated sibling merge. Count fake launches for the stale step and for an independent ready step. Require zero for the stale step and one verified merge for the independent step. Show the revision and next action at exit. Recovery is a separate step.

## Done when

The gate passes and the step records the commands, results and revision. Keep the gate and scope from the plan branch.

## Results

Revision: `424acc6`.

Behavior:

- `lib/resume_step.py` compares the step file at the saved step base with the step file at the committed plan head. The compared fields are `gate`, `touches`, `agent`, `fallback`, `run`, `depends_on` and `lane`. Both drivers use it.
- `AMENDED STEP`: a compared field changed, or the plan removed the step. `HELD STEP`: the fields are equal, but a dependency or the status makes the step ineligible. Neither one starts a worker or uses an attempt. The worktree and branch stay.
- A step that does not start uses no job slot and does not block other steps. Retained steps that share a path or a lane run in different batches.
- If nothing else can run, the exit code is 11. If an operator step also waits, the exit code is 12 and both messages show.
- If the plan removed the step and all other steps are done, the exit code is 0. The message still shows.

Commands and results:

| Command | Result |
| --- | --- |
| `python3 tests/test_resume_amendment.py` | 20 tests OK (10 cases for each driver) |
| `bash tests/run.sh` | `PASS` |
| `bash tests/run-pwsh.sh` | `PASS (PowerShell)` |
| `python3 scripts/check_context.py` | All checks `ok` |

The worker ran each part of the gate as a separate command. The one compound command was denied by the permission mode. The driver runs the exact gate.

Note for step 04b: there is no reconcile command yet. An amended step stays withheld until that step adds one.

## Resume notes

(none)

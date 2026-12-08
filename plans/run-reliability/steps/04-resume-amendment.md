---
id: 04-resume-amendment
status: pending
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
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Detect an amended step before redispatch

## Change

Use the saved step base, step head and committed plan head. Before dispatching a retained worktree, compare the step’s authoritative fields and current eligibility, including dependencies and lane constraints. Queue independent eligible work. A sibling merge with an unchanged eligible step contract must resume normally. If the contract changed, emit the reason and both revisions, retain work and withhold that step without using a worker attempt or spinning. Use existing blocked/wait exit semantics and distinguish an amendment from an operator gate.

Test a retained worktree from the previous driver, changed scope, a new unsatisfied dependency, a lane conflict and an unrelated sibling merge. Count fake launches for the stale step and for an independent ready step. Require zero for the stale step and one verified merge for the independent step. Show the revision and next action at exit. Recovery is a separate step.

## Done when

The gate passes and the step records the commands, results and revision. Keep the gate and scope from the plan branch.

## Resume notes

(none)

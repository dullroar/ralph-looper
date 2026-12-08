---
id: 04b-reconcile
status: pending
depends_on: [04-resume-amendment]
touches:
  - ralph-looper
  - ralph-looper.ps1
  - lib/resume_step.py
  - tests/test_resume_amendment.py
  - tests/run.sh
  - tests/run-pwsh.sh
lane: none
gate: python3 tests/test_resume_amendment.py && bash tests/run.sh && command -v pwsh && bash tests/run-pwsh.sh
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Reconcile a stopped step with its committed amendment

## Change

Provide an explicit, idempotent reconciliation operation through both drivers. Scope the first version to one stopped single-repository step, one identified plan head and clean committed partial work. Acquire the driver lock, verify refs/worktree/base and ancestry, and require an authorized amendment already committed on the plan branch. Record step ID, old and new revisions, reason and previous attempts. Preserve cumulative attempts and cost history across any new retry allowance. Refuse a missing reason, changed head, dirty tree, live run, invalid graph, unmet prerequisites, wrong branch or overlapping active work. Defer when an existing fanout amendment record is required. Do not grant authority through a report or worker-edited spec.

Preserve the old step head until the result is independently verified. Reconcile against the approved plan contract, retain the worker’s commits or equivalent changes, then use normal scope, original-or-authorized gate, secret and merge checks. If work is ready for verification alone, allow those checks without another model call. On conflict or interruption keep a recoverable state. Document which command inspects that state. A failed gate must stay open.

Test a previously old-format worktree, changed scope, new unsatisfied dependency, unrelated sibling merge, clean resume, dirty work, conflicting amendment, concurrent or repeated reconcile and interruption between Git and runtime updates. Assert preserved content, correct counters, full checks and zero redispatch on stale state. For a fanout-managed case prove that ordinary reconciliation cannot stand in for the recorded amendment. Keep Bash and PowerShell behavior together.

## Done when

The gate passes. Record commands, observed results and revision.

## Resume notes

(none)

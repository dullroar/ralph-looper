---
id: 04b-reconcile
status: done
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
claimed_by: claude cli-default
claimed_at: "2026-12-09T02:23:48Z"
evidence: gate passed 2026-12-09 (driver-verified)
---

# Reconcile a stopped step with its committed amendment

## Change

Provide an explicit, idempotent reconciliation operation through both drivers. Scope the first version to one stopped single-repository step, one identified plan head and clean committed partial work. Acquire the driver lock, verify refs/worktree/base and ancestry, and require an authorized amendment already committed on the plan branch. Record step ID, old and new revisions, reason and previous attempts. Preserve cumulative attempts and cost history across any new retry allowance. Refuse a missing reason, changed head, dirty tree, live run, invalid graph, unmet prerequisites, wrong branch or overlapping active work. Defer when an existing fanout amendment record is required. Do not grant authority through a report or worker-edited spec.

Preserve the old step head until the result is independently verified. Reconcile against the approved plan contract, retain the worker’s commits or equivalent changes, then use normal scope, original-or-authorized gate, secret and merge checks. If work is ready for verification alone, allow those checks without another model call. On conflict or interruption keep a recoverable state. Document which command inspects that state. A failed gate must stay open.

Test a previously old-format worktree, changed scope, new unsatisfied dependency, unrelated sibling merge, clean resume, dirty work, conflicting amendment, concurrent or repeated reconcile and interruption between Git and runtime updates. Assert preserved content, correct counters, full checks and zero redispatch on stale state. For a fanout-managed case prove that ordinary reconciliation cannot stand in for the recorded amendment. Keep Bash and PowerShell behavior together.

## Done when

The gate passes. Record commands, observed results and revision.

## Evidence

Revision `594e5f6`. The parts of the gate ran as separate commands on Linux with `pwsh` installed.

| Command | Result |
| --- | --- |
| `python3 tests/test_resume_amendment.py` | 46 tests, OK, none skipped (Bash and PowerShell) |
| `bash tests/run.sh` | PASS |
| `bash tests/run-pwsh.sh` | PASS (PowerShell) |
| `python3 scripts/check_context.py` | All checks ok |

Operation:

- `ralph-looper --repo PATH --plan NAME --reconcile STEP --plan-head SHA --reason TEXT [--verify-only]`
- `ralph-looper.ps1 -Repo PATH -Plan NAME -Reconcile STEP -PlanHead SHA -Reason TEXT [-VerifyOnly]`
- Inspect the state with `--reconcile-status STEP` or `-ReconcileStatus STEP`.

Notes for the next steps (for example the runbook in step 05):

- Reconciliation gives no new retry allowance. The attempt counter stays. A step that was blocked gets one more worker attempt, then it is blocked again if it fails.
- A fanout child plan can reconcile only after `fanout.py amend` recorded each commit that changed the step contract.
- The interruption test builds the stopped state by hand. It does not kill the process.
- `ralph-looper.ps1` returned exit 1, not 3, when the lock was held. This step fixed that line. Other `Write-Error` lines with `exit 2` in that file probably have the same fault. This step did not change or test them.

## Resume notes

(none)

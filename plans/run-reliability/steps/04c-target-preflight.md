---
id: 04c-target-preflight
status: pending
depends_on: [04b-reconcile]
touches:
  - ralph-looper
  - ralph-looper.ps1
  - lib/target_preflight.py
  - tests/test_target_preflight.py
  - tests/run.sh
  - tests/run-pwsh.sh
lane: none
gate: python3 tests/test_target_preflight.py && bash tests/run.sh && command -v pwsh && bash tests/run-pwsh.sh
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Run the target checker before dispatch

## Change

Call the target’s committed `scripts/plan_preflight.py plans/<name>` in both driver run paths. Use the authoritative plan revision and the target root as the working directory. Validate the active plan before the first worker, on process restart, and before dispatch against a changed graph or checker. Include steps added by a completed audit and amendments that change gates, lanes, scope or dependencies. Reuse a passing result when the checked inputs are identical. Bind selection to the checked revision. Keep the read-only batch preview separate.

Use the existing template exit codes. Exit 0 (including notes) permits dispatch. On conflict or checker error, emit the step pair or original diagnostic and return a non-success result before any new worker or attempt. A genuinely absent checker gives a visible compatibility notice so that the adoption child itself can start. A broken or unreadable checker must fail. Load from the authorized plan commit, never a worker’s edited copy. Run under the existing credential restrictions.

Exercise real Bash and PowerShell driver entry points in scratch repositories with clean, latent path overlap, shared lane, note-only, malformed, absent and tampered worker-copy cases. Count worker launches. Test restart and a new conflict introduced between batches. Confirm one successful dispatch after correction and zero on a checker failure. Leave the checker algorithm in the target.

## Done when

The gate passes. Record the revision, commands and observed results. Preserve the evidence needed to resume.

## Resume notes

(none)

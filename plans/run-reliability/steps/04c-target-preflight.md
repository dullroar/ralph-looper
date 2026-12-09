---
id: 04c-target-preflight
status: done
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
claimed_by: claude cli-default
claimed_at: "2026-12-09T02:32:47Z"
evidence: gate passed 2026-12-09 (driver-verified)
---

# Run the target checker before dispatch

## Change

Call the target’s committed `scripts/plan_preflight.py plans/<name>` in both driver run paths. Use the authoritative plan revision and the target root as the working directory. Validate the active plan before the first worker, on process restart, and before dispatch against a changed graph or checker. Include steps added by a completed audit and amendments that change gates, lanes, scope or dependencies. Reuse a passing result when the checked inputs are identical. Bind selection to the checked revision. Keep the read-only batch preview separate.

Use the existing template exit codes. Exit 0 (including notes) permits dispatch. On conflict or checker error, emit the step pair or original diagnostic and return a non-success result before any new worker or attempt. A genuinely absent checker gives a visible compatibility notice so that the adoption child itself can start. A broken or unreadable checker must fail. Load from the authorized plan commit, never a worker’s edited copy. Run under the existing credential restrictions.

Exercise real Bash and PowerShell driver entry points in scratch repositories with clean, latent path overlap, shared lane, note-only, malformed, absent and tampered worker-copy cases. Count worker launches. Test restart and a new conflict introduced between batches. Confirm one successful dispatch after correction and zero on a checker failure. Leave the checker algorithm in the target.

## Done when

The gate passes. Record the revision, commands and observed results. Preserve the evidence needed to resume.

## Resume notes

Nothing remains. Code revision: `b30536a`.

Commands and results (each run alone):

| Command | Result |
| --- | --- |
| `python3 tests/test_target_preflight.py` | 24 tests OK (12 cases for each driver) |
| `bash tests/run.sh` | PASS |
| `bash tests/run-pwsh.sh` | PASS (PowerShell) |
| `python3 tests/test_resume_amendment.py` | 46 tests OK (run before the one-line notice check was in the shell suites) |
| `python3 scripts/check_context.py` | all ok |

Observed worker launches, the same for Bash and PowerShell:

- Latent path overlap, shared lane, malformed step, broken checker and checker that is not a file: exit 11, zero launches, no attempt, no ledger.
- Latent overlap after correction: one launch.
- Clean plan, note only and absent checker: all steps run. The absent checker gives a `NOTICE` line.
- Conflict from audit-added steps: one launch (the audit), then exit 11. After correction, the two new steps run.
- Checker changed between batches: the new checker stops the second batch.
- A worker copy or an uncommitted copy of the checker does not change the result.
- Equal inputs in one process: one checker run for two batches. A new process checks again.

Decisions:

- The checker runs in a detached worktree of the plan commit, `<work>/preflight/tree`. This is the target root for the checker. The picker reads the same tree.
- "Equal inputs" are the Git trees of `scripts/` and `plans/<plan>/`. A target checker that reads other files does not cause a new check when only those files change.
- The tests use a stand-in checker with the template exit codes. They do not run the pinned template checker. The rollout steps prove the real copy.
- `--reconcile --verify-only` starts no worker, so it does not run the checker.
- `docs/planning.md` is outside `touches`. Step 05 can describe the automatic check there.

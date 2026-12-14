---
id: 05-driver-escalation
status: pending
depends_on: [01-levels, 02-suite-ids, 02b-suite-summary, 04-driver-evidence]
touches:
  - ralph-looper
  - ralph-looper.ps1
  - lib/pick_step.py
  - lib/resume_step.py
  - lib/usage.py
  - tests/test_escalation.py
  - tests/test_resume_amendment.py
  - tests/test_explain_batch.py
  - tests/run.sh
  - tests/run-pwsh.sh
lane: none
gate: python3 tests/test_escalation.py && python3 tests/test_resume_amendment.py && python3 tests/test_explain_batch.py && bash tests/run.sh && command -v pwsh && bash tests/run-pwsh.sh && python3 scripts/check_context.py
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Run the owed level before the merge of a step

## Change

Change both drivers in one commit. Implement "The schedule" row "Before the merge, if the step owes more" of the [design](../design.md).

- Read `test-levels.toml` from the plan commit of the step, never from the step worktree. Validate it before dispatch, with the target preflight. An invalid file starts no worker (exit 11). A missing file gives the notice line of the design one time for each run.
- Add `test_level` to the protected keys of `lib/pick_step.py` and to the contract keys of `lib/resume_step.py`. A worker that changes it fails the attempt at the contract check. An amendment that changes it needs reconciliation.
- After the gate and the scope check pass, ask `lib/levels.py owed` with the changed paths and the `test_level` of the step. If the step owes `regression` or `full`, run the commands of that level in the step worktree, with the timeout of the level. Keep the log in `logs/check-<step>-<level>.out`. Write an evidence record of kind `escalation`.
- If the rule has `compare_ids`, get the test IDs and the duration of each command for the base tree and for the step tree. Use a fresh record of the base tree when there is one. Compare with `lib/suite_ids.py compare` and `plans/<plan>/retired-tests.tsv` from the plan commit. A difference, or unknown IDs, fails the check.
- A failed owed check fails the attempt, with the outcome stage `escalation` and a result line that names the rule and the log. The worker continues in the same worktree on the next attempt. `--reconcile --verify-only` runs the owed check too.
- Add the capability word `test-levels`.

Test both driver entry points with a fake agent and a declaration in the scratch target: a step that owes nothing, one for each sensitive group, a planner `test_level`, a change to the declaration, a worker copy of the declaration that removes a rule, a worker that changes `test_level`, a lost test, a new duplicate, a new skip, a retired test with an owner, unknown IDs, and a target without the file. Count worker launches, gate runs and level runs in each case.

## Do not change

The secret guard still runs after the owed check and before the merge. The gate.

## Done when

The gate passes. Record the revision, the commands, the results and each skipped check in this file.

## Resume notes

- Failing command: `command -v pwsh` (not found; the Bash tool also denied it, and no `pwsh` file exists in `/usr/bin`, `/opt` or `/usr/local`)
- Working revision: `f08f1f5`
- Observed phase: setup
- Saved work: none. No driver code changed. I read the step file, plan and design only.
- Missing permission or path: `pwsh` (PowerShell 7) on this host. Also, Bash allowed only some simple commands (`git status`, `wc`) and denied `command -v`, `ls` and `git log`.
- Next verification: install PowerShell 7 on the host, then run `command -v pwsh && bash tests/run-pwsh.sh`.

Why I stopped: the gate needs `pwsh` and the plan says it was missing on 2026-12-14. This step must change `ralph-looper` and `ralph-looper.ps1` in one commit and keep them equal. I cannot test the PowerShell driver or pass the gate here, so I did not guess at a change that I cannot verify. The Bash tool also blocks the test runs that the gate needs.

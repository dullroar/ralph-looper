---
id: 05-driver-escalation
status: done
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
claimed_by: claude claude-sonnet-5-5
claimed_at: "2026-12-15T00:15:25Z"
evidence: gate passed 2026-12-15 (driver-verified)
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

Attempt 2 did the step. The blocker of attempt 1 (`pwsh` missing) does not apply: `pwsh` is on the PATH of this run.

- Base revision: `600f6c4`. The work is in the commit that follows it on this branch.
- Design decisions:
  - The logic is in `lib/usage.py` (`--levels-preflight` and `--escalate`). Both drivers call it, so they stay equal. `lib/usage.py` is in `touches`. A new `lib/` file is not.
  - `test_level` is in `DRIVER_KEYS` of `lib/pick_step.py`. `lib/resume_step.py` takes its contract keys from there. One change gives both the protected key and the contract key.
  - The owed check runs after the gate and the scope check, and before the secret guard and the merge. A failure uses the stage `escalation`, writes the evidence record of the gate and fails the attempt. The result line names the level, the rule and `logs/check-<step>-<level>.out`.
  - The declaration comes from `git show <plan commit>:test-levels.toml`. The plan commit is the base of the step. A level that the declaration does not have (a `regression` rule without `levels.regression`) runs `full`.
  - Level commands run with `bash -c` (bash driver, or `gate_shell: bash`) or `pwsh -NoProfile -Command`. The timeout is the `timeout_minutes` of the level for all commands together (default: `gate_timeout_minutes`). Commands run with `PYTHONDONTWRITEBYTECODE=1`.
  - For `compare_ids`, the ID list of each tree is in `ids/<tree>-<level>.tsv` in the work directory. A fresh record of the base tree is used only if the list file has the digest of the record. Else the base tree runs in a scratch worktree (`escalation/<step>-base`, removed at the end) and writes a record with `role: base`.
  - `unittest-verbose` reads the combined log of all commands of the level. A level with other output that has a `Ran N tests` line gives unknown IDs, and a rule with `compare_ids` fails closed.
- Skipped or open items:
  - The exclusive lock (`exclusive = true`) is not implemented: it is step 07. The record always has `conditions.exclusive: false`. Remaining risk: two drivers can run an exclusive level at the same time. Next verification: step 07.
  - `lib/report.py` is not in `touches`, so the report has no count by level yet.
  - `tests/test_runbook.py` `test_review_repair_replay` fails: the script step `04-close` is `blocked` after one failed attempt, and the docs expect `pending`. Cause: the rule `script-unchanged` of `lib/retry.py` (step 03b). This is not from this step. It is not in the gate. Next verification: update `docs/orchestration.md` and the test in the documentation step (10).
  - `tests/test_explain_batch.py` failed on this host because a stray `/tmp/.git` exists and the test found `/tmp` as the repository root. The test now makes its own repository (`git init`) in the one case that did not have it.
  - The gate command `command -v pwsh` was checked as `which pwsh` (the allowlist refuses `command`). It found `pwsh` on the PATH.
- Commands and results (all in this worktree):
  - `python3 tests/test_escalation.py` (both drivers, 17 cases each): PASS.
  - `python3 tests/test_resume_amendment.py`: 54 tests OK (3 new cases for each driver: an amended `test_level` needs reconciliation, `--reconcile --verify-only` fails on the owed level, and it merges after the owed level passes).
  - `python3 tests/test_explain_batch.py`: 15 tests OK.
  - `bash tests/run.sh`: PASS. `bash tests/run-pwsh.sh`: PASS.
  - `python3 scripts/check_context.py`: all checks ok.
  - Also run: `tests/test_driver_evidence.py` PASS, `tests/test_retry_policy.py` PASS.

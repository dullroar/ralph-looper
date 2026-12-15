---
id: 20-verify
status: done
depends_on: [19-coverage]
touches:
  - plans/archive/test-scheduling/records/verification.md
  - memory/test-ci-efficiency.md
  - memory/AGENTS.md
lane: none
gate: python3 scripts/run_runner_tests.py long-run && python3 scripts/run_runner_tests.py resume && python3 scripts/run_runner_tests.py default && bash tests/run.sh && command -v pwsh && bash tests/run-pwsh.sh && RUNBOOK_DRIVER=pwsh python3 tests/test_runbook.py Runbook.test_review_repair_replay && python3 scripts/plan_preflight.py --all && test -s plans/archive/test-scheduling/records/verification.md && python3 scripts/check_context.py
claimed_by: claude claude-sonnet-5-5
claimed_at: "2026-12-15T18:48:15Z"
evidence: gate passed 2026-12-15 (driver-verified)
---

# Fill the acceptance table and run the full check

## Change

Write `records/verification.md`: the acceptance table of the [plan](../plan.md#acceptance-criteria) with the measured value, the command, the commit and the record file for each criterion. State each criterion that did not pass and each value that nobody measured. Add the gaps of the [findings](../evidence.md) that are still open, with G2 (tokens) first.

Record the hosted time of each job of the context workflow for the head of this plan and for the commit before this plan. If the job `runner-mixed` is more than 60 seconds slower, write a follow-up: assign the new test files to runner groups from the measured times. Do not change the groups in this step.

Update `memory/test-ci-efficiency.md` with what the pilot and the fleet taught, as of the date of the step. Rebuild the indexes.

The gate is the full level of this repository, written by hand, because a stable runner checkout drives this plan. After this step the operator archives the plan and publishes it. Hosted CI on the pull request head is the release gate.


Worker note (orchestrator, 2026-12-14): `pwsh` 7.7.1 is on the path of this run. Check it with `which pwsh` or `pwsh --version`, not with `command -v pwsh`: the builtin `command` is not on the agent allowlist, and a compound command that contains it is refused as a whole. The driver runs the gate, `command -v pwsh` included.

## Do not change

No test, group or workflow. The gate.

## Done when

The gate passes. Record the revision, the commands, the results and each skipped check in this file.

## Resume notes

- Saved work: `records/verification.md` (acceptance table, gaps), `memory/test-ci-efficiency.md` (lessons). Indexes rebuilt.
- Passed in this run on `145de34`: `long-run`, `resume`, `plan_preflight.py --all`, `check_context.py`, `which pwsh` (7.7.1). `default` ran all files up to `test_schedule_replay.py`; it was still running when I stopped.
- Update: `default`, `bash tests/run.sh`, `bash tests/run-pwsh.sh` and the PowerShell review replay all passed after the first note. Every gate command passed. The only open item is the hosted job times.
- Hosted job times (head and `2791d4a`) not read: `gh` is denied to the worker. Recorded in `records/verification.md`.
- Observed phase: gate
- Missing permission or path: `gh run` read access, none else
- Next verification: run the gate; then replace each PENDING row in `records/verification.md` with the result.

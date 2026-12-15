---
id: 06-driver-checkpoints
status: done
depends_on: [05-driver-escalation]
touches:
  - ralph-looper
  - ralph-looper.ps1
  - lib/checkpoint.py
  - tests/test_checkpoint.py
  - tests/test_escalation.py
  - tests/run.sh
  - tests/run-pwsh.sh
lane: none
gate: python3 tests/test_checkpoint.py && bash tests/run.sh && command -v pwsh && bash tests/run-pwsh.sh && python3 scripts/check_context.py
claimed_by: claude claude-sonnet-5-5
claimed_at: "2026-12-15T01:00:41Z"
evidence: gate passed 2026-12-15 (driver-verified)
---

# Run regression checkpoints and acceptance on the frozen plan head

## Change

Write `lib/checkpoint.py` for the decisions. Change both drivers in one commit to call it.

- `due`: after a batch, say if a regression checkpoint is due: `regression_every` merged steps since the last fresh regression record, or a rule that asks for it.
- A checkpoint runs between batches, with the driver lock held and no worker running. Make a detached worktree of the plan head in the work directory, as the target preflight does. Run the commands of the level there. Write an evidence record of kind `checkpoint`. Remove the worktree.
- When a regression checkpoint fails, run the level on each merge commit since the last fresh record, oldest first, and stop at the first failure. Print `CHECKPOINT FAILED: regression at <commit>; first failing merge: <step> <commit>; log: <file>` and exit 13. Count no attempt and start no worker. The next run checks again and continues only after a pass.
- When all steps are done and the target has a declaration, look for a fresh record of kind `acceptance` and level `full` for the tree of the plan head. If there is none, run the full level, with its test IDs. On a pass print `ACCEPTED: full at <commit> tree <tree>` and exit 0. On a failure print `ACCEPTANCE FAILED` with the log and exit 13.
- Add `--check LEVEL` (`-Check`): run a level on the plan head now and write a record of kind `manual`. Exit 0 or 13.
- Add the capability word `checkpoints`. Document exit 13 in the usage text of both drivers.

Test both driver entry points with a fake agent: `regression_every` of 0, 1 and 4; a break at the first, a middle and the last merge of a batch; a restart after a failed checkpoint; a repair step that the orchestrator adds, then a pass; acceptance with a fresh record (no second run); acceptance after a new commit on the plan branch (stale, runs again); a target without the file (today's behavior and the notice); `kill -9` during a checkpoint, then a restart.


Worker note (orchestrator, 2026-12-14): `pwsh` 7.7.1 is on the path of this run. Check it with `which pwsh` or `pwsh --version`, not with `command -v pwsh`: the builtin `command` is not on the agent allowlist, and a compound command that contains it is refused as a whole. The driver runs the gate, `command -v pwsh` included.


Orchestrator decision (2026-12-14, after attempt 2): `tests/test_escalation.py` is in `touches` now. Acceptance on the frozen plan head is the design of this step, so a case of step 05 that ends with exit 0 and a declared full level that counts runs must expect the acceptance run (`full1`, `full2`) at the end. Change only those expectations. Do not remove a case, do not weaken an assertion, and do not change the cases that exit 11, have a weak full command, or have no declaration or an invalid one.

## Do not change

A checkpoint never changes a step status, an attempt count or the plan branch. The gate.

## Done when

The gate passes. Record the revision, the commands, the results and each skipped check in this file.

## Resume notes

Attempt 3: `tests/test_escalation.py` expectations now include the acceptance run (`full1`, `full2`) at the end of each
case that exits 0 with a counting full level. No case removed, no assertion weakened. Results, each run alone:
`python3 tests/test_checkpoint.py` PASS (bash and pwsh), `python3 tests/test_escalation.py --driver both` PASS,
`bash tests/run.sh` PASS, `which pwsh` found 7.7.1, `bash tests/run-pwsh.sh` PASS, `python3 scripts/check_context.py` ok.
Skipped checks: none.

Older notes (attempt 1, now solved):

- Failing command: `bash tests/run.sh` (exit 1, section 11e; `python3 tests/test_escalation.py --driver bash` says
  `nothing owed: level runs ['full1', 'full2'], expected []`)
- Working revision: the commit of this branch that holds these notes
- Observed phase: gate
- Saved work: `lib/checkpoint.py`, `tests/test_checkpoint.py`, `ralph-looper`, `ralph-looper.ps1`, `tests/run.sh`, `tests/run-pwsh.sh`
- Missing permission or path: write access to `tests/test_escalation.py` (not in `touches`)
- Next verification: `python3 tests/test_checkpoint.py && bash tests/run.sh && which pwsh && bash tests/run-pwsh.sh && python3 scripts/check_context.py`

Cause: this step makes both drivers run the acceptance run (full level) at "ALL STEPS DONE". The cases of
`tests/test_escalation.py` end in a finished plan with a declaration, and they count the level runs. They expect no run
after the last merge. Now the full commands (`full1`, `full2`) run once more at the end. The right change to that test:
for a case that exits 0 with a declaration whose full level counts runs, append the acceptance run (`full1`, `full2`) to
the expected list (the cases with `weak` full commands add nothing). A case that fails (exit 11) adds nothing.
Also check the case "fresh base" and the `invalid declaration` and `no declaration` cases: they need no change.

What is done and tested (both drivers, `python3 tests/test_checkpoint.py` passes, also `--driver pwsh` with pwsh 7.7.1):
- `lib/checkpoint.py`: `after-batch`, `acceptance` and `check` modes. The decision `due()` is pure.
- Both drivers call it at the top of each loop (between batches, lock held, no worker), at ALL STEPS DONE, and for
  `--check LEVEL` / `-Check LEVEL`. Capability word `checkpoints`. Exit 13 is in both usage texts. `regression_every`
  is read from `loop.yaml`.
- Decisions (the design leaves them open):
  - "A rule that asks for it" means: a merged step whose escalation record ran beside batch peers (the combined plan head
    was never tested). A single step that ran its owed level does not ask again.
  - The count of merged steps starts at the last passing, exact record (kind checkpoint, manual or acceptance; level
    regression or full; commands and declaration equal to the current ones) on an ancestor of the head. Records of the
    first-failing-merge search have `role: bisect` and never reset the count.
  - A failed head checkpoint blocks the run only while the plan head is the failed commit or a step merged after it. A
    plan commit without a new merge (the repair step that the orchestrator adds) lets the steps run. The checkpoint runs
    again after the repair merges. Without this rule a repair step could never run.
  - Acceptance fails closed if the level declares `ids` and the IDs cannot be read.
  - A target with only a `full` level uses it for the checkpoints.
- Skipped checks: none in the gate commands that ran. `bash tests/run.sh` and `bash tests/run-pwsh.sh` were not run to the
  end, because section 11e of `run.sh` fails (see above). Remaining risk: sections after 11e of `run.sh` (12) and the
  PowerShell suite sections 1 to 6 were not observed with the new code in one run. `python3 tests/test_checkpoint.py` and
  `python3 scripts/check_context.py` passed. `python3 tests/test_resume_amendment.py`, `tests/test_driver_evidence.py --driver bash`
  and `tests/test_retry_policy.py --driver bash` passed.

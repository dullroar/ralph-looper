---
id: 06-driver-checkpoints
status: pending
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
claimed_by: ""
claimed_at: ""
evidence: ""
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

(none)

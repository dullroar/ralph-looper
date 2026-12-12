# Improve implementation and review in Ralph plans

## Ralph loop prompt

> Read `AGENTS.md`, this goal, `plans/agent-engineering/plan.md` and your assigned step. Work in the assigned worktree and change only paths in `touches`. Run the gate as written and commit your work. Record the command, result and any checks you could not run in the step file. If blocked, save the evidence and next action in Resume notes. The driver records verified status. Operator steps stay with the operator.

## Goal

Use the smallest complete implementation, review the actual behavior of changes, and make review decisions easy to resume. Keep the driver’s existing scope checks, independent gates and credential separation. Make the shared guidance available to new repositories through `repo-template` and use it in `ralph-looper` itself.

## Done when

- Both READMEs say “Some ideas here were taken from [Ponytail](https://github.com/DietrichGebert/ponytail) with great gratitude.”
- The template’s coding rules, review skill and shortcut scanner pass in a fresh repository made from the published template. Ralph uses the same review skill and coding rules.
- An offline replay finds a defect, records the decision, runs a repair through Ralph’s normal gate, and reviews the new candidate. Restart, stale review, incomplete evidence and exhausted limits produce the expected outcomes.
- Fixed mutations demonstrate that selected review and plan controls reject bad inputs. An experiment protocol is ready for a separately approved benchmark.

---
id: p04-probe
status: pending
depends_on: [p02-declare]
touches:
  - plans/test-levels/records/probe.md
  - plans/test-levels/steps/p04-probe.md
lane: none
requirements: [R4]
gate: test -s plans/test-levels/records/probe.md && grep -q '^fixture-fault-caught-at: escalation-before-merge$' plans/test-levels/records/probe.md && grep -q '^cross-fault-caught-at: regression-checkpoint$' plans/test-levels/records/probe.md && grep -q '^exclusive-overlaps: 0$' plans/test-levels/records/probe.md && grep -q '^exclusive-lock-wait-ms: ' plans/test-levels/records/probe.md && grep -q '^exclusive-duration-alone-seconds: ' plans/test-levels/records/probe.md && grep -q '^result: pass$' plans/test-levels/records/probe.md && python3 scripts/build_indexes.py --check && python3 scripts/plan_preflight.py plans/test-levels && python3 scripts/check_context.py && git diff --check
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Inject two faults and run two exclusive checks at the same time

## Change

- Find the runner as in `p01-audit`. Check that `plans/archive/test-scheduling/pilot/probe.py` exists there.
- The tool needs a regression command. If `test-levels.toml` has no regression level, set this step `blocked` and write the reason in "Resume notes". The owner decides.
- Choose the fault commands from the target. They change tracked files in a scratch clone only.
  - `--fixture-break`: a command that breaks the shared fixture (for example, it writes invalid content in `--fixture-file`).
  - `--cross-file` and `--cross-break`: a file that a test of the regression level depends on, and a command that breaks it so that the regression command fails. A focused check of the marker line still passes. The cross-file must not match an `escalate` rule, else the first check catches it.
- Run the tool. The exclusive checks use the full command of the declaration, so Docker runs there too.
  `python3 -I <runner>/plans/archive/test-scheduling/pilot/probe.py --target . --fixture-file <F> --files <F1> <F2> --fixture-break "<cmd>" --cross-file <G> --cross-break "<cmd>" --out <scratch>/probe.md --scratch <new empty directory>`
  The tool reads the committed state, so commit your work first.
- Copy the record to `plans/test-levels/records/probe.md`. Do not edit a line. Add a section `## Notes` with the fault commands that you used and the lock waits in plain words.
- If a fault is not caught at the planned point, the tool exits 1. Do not change the tool or the fault to hide it. Set this step `blocked` and write the record lines in "Resume notes".

## Do not change

- The tools of the runner and any file of the target.
- A line of the record.

## Already done by earlier steps

- p02: the declaration. The levels and the escalate rules exist.

## Done when

- The gate passes.
- Record the revision, the command and the result in "Resume notes".

## Record

Set `status: done`. Fill `evidence` with the gate command, the result and the date.
If you cannot finish, write "Resume notes" below. Keep the status `in_progress`.

Worker note (orchestrator): read `RALPH_RUNNER`, `REPOS_ROOT` and `RALPH_WORK` with `env` or `python3 -c "import os; print(os.environ.get('RALPH_RUNNER'))"`, then write the literal path into each later command. The agent allowlist refuses `printenv`, commands that expand a variable such as `$RALPH_RUNNER`, and `ls`, `mkdir` or `cd` on paths outside this worktree. `python3 <literal path>/plans/archive/test-scheduling/pilot/<tool>.py ...` is allowed, and the tools make their own scratch directories. A refused command is not a refused Bash: try the allowed form before you report `blocked`.

## Resume notes

(none)

---
id: p01-audit
status: pending
depends_on: []
touches:
  - plans/test-levels/records/audit.md
  - plans/AGENTS.md
  - plans/test-levels/steps/p01-audit.md
lane: none
requirements: [R1]
gate: test -s plans/test-levels/records/audit.md && grep -Eq '^base-commit: [0-9a-f]{40}$' plans/test-levels/records/audit.md && grep -Eq '^python-version: 3\.' plans/test-levels/records/audit.md && grep -q '^ci-command: ' plans/test-levels/records/audit.md && grep -Eq '^run-3-seconds: [0-9.]+$' plans/test-levels/records/audit.md && (grep -q '^result: pass$' plans/test-levels/records/audit.md || grep -q '^report-split: yes$' plans/test-levels/records/audit.md) && python3 scripts/build_indexes.py --check && python3 scripts/plan_preflight.py plans/test-levels && python3 scripts/check_context.py && git diff --check
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Audit the base state and the test IDs of the target

## Change

- Run `python3 scripts/build_indexes.py` first. It lists the plan `test-levels` in `plans/AGENTS.md`.
- Find the runner. Use the directory in `RALPH_RUNNER` if it is set, else `$REPOS_ROOT/ralph-looper`. Check that `plans/archive/test-scheduling/pilot/audit.py` and `lib/suite_ids.py` exist there. If they do not, set this step `blocked`. Do not use another tool in its place.
- Find the command of the full suite: the one that the hosted workflow and `scripts/test_docker.sh` run. The Docker daemon must run. If it does not, set this step `blocked` and write `Missing permission or path: docker`.
- Run the audit with the suite command of the target. It makes three runs. Write the record in a scratch directory:
  `python3 -I <runner>/plans/archive/test-scheduling/pilot/audit.py --target . --suite-cmd "<the suite command>" --out <scratch>/audit.md --scratch <new empty directory>`
  The tool reads the committed state of this repository and writes only in the scratch directory and the record file.
- Copy the record to `plans/test-levels/records/audit.md`. Add after the last line a section `## Notes`. List each test that hosted CI does not run (compare the workflow commands of the record with the tests of the target) and each other finding. Write `none` if there is nothing.
- If the tool reports `report-split: yes` (exit 2), keep the record as it is. The step `p02-declare` fixes the report and runs the audit again. The gate accepts this record.
- If the three ID lists differ (`ids-equal: no`, exit 1), do not run again to get a pass. Set this step `blocked` and write the `id-differs` lines in "Resume notes".

## Do not change

- Any file of the target except the record, the index and this step file. The gate.
- The code of the target or its tests.

## Already done by earlier steps

- None. This is the first step.

## Done when

- The gate passes.
- Record the revision, the command and the result in "Resume notes".

## Record

Set `status: done`. Fill `evidence` with the gate command, the result and the date.
If you cannot finish, write "Resume notes" below. Keep the status `in_progress`.

Worker note (orchestrator): read `RALPH_RUNNER`, `REPOS_ROOT` and `RALPH_WORK` with `env` or `python3 -c "import os; print(os.environ.get('RALPH_RUNNER'))"`, then write the literal path into each later command. The agent allowlist refuses `printenv`, commands that expand a variable such as `$RALPH_RUNNER`, and `ls`, `mkdir` or `cd` on paths outside this worktree. `python3 <literal path>/plans/archive/test-scheduling/pilot/<tool>.py ...` is allowed, and the tools make their own scratch directories. A refused command is not a refused Bash: try the allowed form before you report `blocked`.

## Resume notes

(none)

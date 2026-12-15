---
id: p03-measure
status: pending
depends_on: [p02-declare]
touches:
  - plans/test-levels/records/measure.md
  - plans/test-levels/steps/p03-measure.md
lane: none
requirements: [R3]
gate: test -s plans/test-levels/records/measure.md && grep -Eq '^\| full \| 3 \| 0 \| 6/6 \|' plans/test-levels/records/measure.md && grep -Eq '^\| new \| 3 \| 0 \| 6/6 \|' plans/test-levels/records/measure.md && grep -q '^median-full: ' plans/test-levels/records/measure.md && grep -q '^median-new: ' plans/test-levels/records/measure.md && grep -q '^full-run-reduction-percent: ' plans/test-levels/records/measure.md && grep -Eq '^criterion-7: (met|not met: .+)$' plans/test-levels/records/measure.md && grep -q '^acceptance-ids-equal: ' plans/test-levels/records/measure.md && python3 scripts/build_indexes.py --check && python3 scripts/plan_preflight.py plans/test-levels && python3 scripts/check_context.py && git diff --check
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Measure the old and the new schedule in scratch clones

## Change

- Find the runner as in `p01-audit`. Check that `plans/archive/test-scheduling/pilot/measure.py` exists there.
- Choose the fixture inputs from the target. `--fixture-file`: a tracked shared fixture that many tests use. `--files`: five tracked text files where one appended marker line `# pilot-measure NN` does no harm (documents, scripts or comments). The tool appends the lines in a scratch clone only. `sed -i '/^# pilot-measure/d' FILE` reverses them. If the fixture file cannot take a `#` line, give `--fixture-run` a reversible command.
- Run the tool with three repeats. It reads `--full-cmd`, `--regression-cmd` and `--ids` from `test-levels.toml` if you leave them out. The tool reads the committed state, so commit your work first.
  `python3 -I <runner>/plans/archive/test-scheduling/pilot/measure.py --target . --fixture-file <F> --files <F1> <F2> <F3> <F4> <F5> --repeats 3 --out <scratch>/measure.md --scratch <new empty directory>`
- Copy the record to `plans/test-levels/records/measure.md`. Do not edit a number. If `criterion-7` says `not met`, keep it: the record must say why. Add a section `## Notes` with one sentence for each reason and the facts that you know about the cause (for example, that the image build dominates the time).
- If the tool exits 1, a run did not finish. Read the `run-failed` line, find the cause and run again. Do not change the tool or a gate.

## Do not change

- The tools of the runner, the declaration and any file of the target.
- A number in the record.

## Already done by earlier steps

- p01 and p02: the audit and the declaration. The full command and the IDs are known.

## Done when

- The gate passes. The record has the counts and the times of both arms, three repeats each, and the line `criterion-7`.
- Record the revision, the command and the result in "Resume notes".

## Record

Set `status: done`. Fill `evidence` with the gate command, the result and the date.
If you cannot finish, write "Resume notes" below. Keep the status `in_progress`.

Worker note (orchestrator): read `RALPH_RUNNER`, `REPOS_ROOT` and `RALPH_WORK` with `env` or `python3 -c "import os; print(os.environ.get('RALPH_RUNNER'))"`, then write the literal path into each later command. The agent allowlist refuses `printenv`, commands that expand a variable such as `$RALPH_RUNNER`, and `ls`, `mkdir` or `cd` on paths outside this worktree. `python3 <literal path>/plans/archive/test-scheduling/pilot/<tool>.py ...` is allowed, and the tools make their own scratch directories. A refused command is not a refused Bash: try the allowed form before you report `blocked`.

## Resume notes

(none)

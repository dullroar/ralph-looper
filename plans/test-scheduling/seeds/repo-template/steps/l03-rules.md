---
id: l03-rules
status: pending
depends_on: [l02-plan-templates]
touches:
  - AGENTS.md
  - docs/ralph-looper.md
  - memory/test-ci-efficiency.md
  - plans/test-levels/steps/l03-rules.md
lane: none
gate: grep -q 'test-levels.toml' AGENTS.md && grep -q 'docs/planning.md#the-test-schedule' AGENTS.md && grep -q 'test-levels.toml' docs/ralph-looper.md && grep -q 'test-levels.toml' memory/test-ci-efficiency.md && python3 scripts/build_indexes.py --check && python3 scripts/check_context.py && python3 tests/test_levels_parity.py && git diff --check
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Write the three rules and update the run description

## Change

- `AGENTS.md`, section `### plans/`: add three bullets after the "Contract rule" bullet. Keep each one short. Keep the file in Simplified Technical English. Keep all other rules.
  1. A step has a focused gate: the tests that prove its change. Do not put the full suite in each gate.
  2. `test-levels.toml` holds the test levels and the sensitive paths of this repository. A step that changes a sensitive path owes a broader level before the merge. Set `test_level` in the step file when the paths do not show the risk. The `full` level equals the gate in "Local and hosted verification".
  3. The driver runs the broader levels: a regression check after a batch of merged steps (if declared), and the `full` level on the plan head when all steps are done. Hosted CI on the pull request head stays the release gate. Link to the planner guide of the runner: `https://github.com/dullroar/ralph-looper/blob/main/docs/planning.md#the-test-schedule`.
- `docs/ralph-looper.md`, section `## How a run works`: rewrite the list so that it shows where the levels run. Keep the numbered list and the first four steps. Use this order:
  - The agent runs the focused `gate` of the step and records `evidence`.
  - If the step changed a path that `test-levels.toml` marks as sensitive, or the step file has `test_level`, the loop runs the owed level before the merge.
  - The loop merges the step into `plan/<plan>`.
  - After a batch of merged steps, the loop can run the regression level (`regression_every` in `loop.yaml`).
  - When all steps are done, the loop runs the `full` level on the plan head. This is acceptance. A failed check ends the run with exit code 13.
  - The loop writes a usage block to `driver.out`.
  Add one sentence: a repository without `test-levels.toml` runs as before. Add: `--evidence` prints whether the evidence of the plan head is fresh, stale or missing. Link to the planner guide of the runner (same URL as above).
- `memory/test-ci-efficiency.md`: keep the front matter and the `gist`. Add two bullets:
  - The `full` level of `test-levels.toml` equals the local gate in `AGENTS.md`. `tests/test_levels_parity.py` compares it with the workflow. Run it after any change to the workflow or the declaration.
  - A step gate is focused. The full suite runs at acceptance. Do not add the full suite to the gate of each step.
## Do not change

- The rules that exist. The `gist` of the memory file. `test-levels.toml`. The gate.
- Files outside `touches`.

## Already done by earlier steps

- l01-declaration: the declaration and the parity test. l02-plan-templates: the plan template text.

## Done when

- The gate passes.
- The three rules are in `AGENTS.md`, each in one or two short sentences. The text has no personal path and no private name.
- Record the revision, the commands and the results in "Resume notes".

## Record

Set `status: done`. Fill `evidence` with the gate command, the result and the date.
If you cannot finish, write "Resume notes" below. Keep the status `in_progress`.

## Resume notes

(none)

---
id: l02-plan-templates
status: pending
depends_on: [l01-declaration]
touches:
  - plans/for-each-plan/plan.md
  - plans/for-each-plan/steps/00-step-template.md
  - plans/test-levels/steps/l02-plan-templates.md
lane: none
gate: grep -q '^## Test schedule' plans/for-each-plan/plan.md && grep -q 'test_level' plans/for-each-plan/steps/00-step-template.md && grep -q 'tests that prove' plans/for-each-plan/steps/00-step-template.md && python3 -m unittest discover -s tests -p 'test_template_smoke.py' && python3 scripts/plan_preflight.py --all && python3 scripts/check_context.py && git diff --check
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Put the test schedule in the plan templates

## Change

- `plans/for-each-plan/plan.md`: add a section `## Test schedule` after `## Parallelism`. Keep the `gist` of the file as it is. The section has:
  - One sentence: the gate of a step runs the tests that prove its change. A broader level runs at another time.
  - A table with the columns `Level`, `Command` and `When`, and three rows with placeholders in angle brackets:
    - Focused: the tests of the files that the step changes. When: the gate of each step.
    - Owed: the level that `test-levels.toml` names for a sensitive path. When: before the merge of a step that changes such a path.
    - Full: the `full` level of `test-levels.toml`. When: acceptance, on the plan head when all steps are done.
  - One sentence: name each step that changes a shared fixture, test discovery, a security control or test infrastructure. The `escalate` rules of `test-levels.toml` cover these paths.
  - A link to the planner guide of the runner: `https://github.com/dullroar/ralph-looper/blob/main/docs/planning.md#the-test-schedule`.
- `plans/for-each-plan/steps/00-step-template.md`:
  - In the front matter, after the line `# acceptance_controls: ...` and its comment line, add a comment block:
    - `# test_level: regression | full`
    - `#   Optional. Ask for a broader level than the escalate rules of test-levels.toml give. A lower value never lowers the result.`
    Keep it a comment. The step template must still pass the plan checks.
  - In the body, under `## Done when`, add one line before the example bullet: `- The tests that prove this step: <test files or test IDs>.`

## Do not change

- The `gist` of `plans/for-each-plan/plan.md`. The front-matter keys of the step template that are not comments. The gate.
- Files outside `touches`.

## Already done by earlier steps

- l01-declaration: `test-levels.toml` and the parity test.

## Done when

- The gate passes.
- The smoke test, which copies these two files into a new plan, passes.
- Record the revision, the commands and the results in "Resume notes".

## Record

Set `status: done`. Fill `evidence` with the gate command, the result and the date.
If you cannot finish, write "Resume notes" below. Keep the status `in_progress`.

## Resume notes

(none)

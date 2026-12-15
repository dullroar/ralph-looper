---
id: 12-template-seed
status: done
depends_on: [11-replay]
touches:
  - plans/archive/test-scheduling/seeds/repo-template
  - plans/archive/test-scheduling/waves/template.tsv
  - plans/archive/test-scheduling/records/seed-check.md
lane: none
gate: test -s plans/archive/test-scheduling/seeds/repo-template/goal.md && test -s plans/archive/test-scheduling/seeds/repo-template/plan.md && test -s plans/archive/test-scheduling/waves/template.tsv && test -s plans/archive/test-scheduling/records/seed-check.md && python3 scripts/check_context.py
claimed_by: claude claude-sonnet-5-5
claimed_at: "2026-12-15T03:35:30Z"
evidence: gate passed 2026-12-15 (driver-verified)
---

# Write the child plan for repo-template

## Change

Write the seed of the child plan `test-levels` for `repo-template` in `seeds/repo-template/`: `goal.md`, `plan.md`, `loop.yaml` and the steps. Write the wave manifest `waves/template.tsv` with the columns of [the fan-out guide](../../../../docs/fanout.md). Follow the [rollout](../rollout.md), phase 2.

The child has four steps:

1. **Declaration.** `test-levels.toml` for the template, from the commands of its `AGENTS.md` section "Local and hosted verification" and its workflow. A parity test, as in step 09 of the parent. `escalate` rules for `tests/fixtures/**`, `scripts/secret_guard.py`, `scripts/check_context.py`, `scripts/controls-requirements.txt`, `controls.toml` and `.github/workflows/**`.
2. **Plan templates.** A "Test schedule" section in `plans/for-each-plan/plan.md`. A comment line for `test_level` in the step template. One line in the step template: name the tests that prove this step.
3. **Rules.** Three short rules in the plans section of `AGENTS.md` (a focused gate for each step; levels and sensitive paths are in `test-levels.toml`; the driver runs the broader levels) and a link to the runner guide. Update `docs/ralph-looper.md` "How a run works" and `memory/test-ci-efficiency.md`. Do not copy the planner guide.
4. **Verify.** Make a fresh repository from the child head in a scratch directory. Run its full level through the tested runner. The verdict must be `fresh`. The existing tests of the template must pass.

Use a script route where a command does the whole job. Each child gate is focused, and the last child step runs the full level. Check the seed with the plan checker of the template in a scratch copy and write the result in `records/seed-check.md`, with the runner commit of step 11.

## Do not change

No copied script of the template. No control, pin or workflow job. The gate.

## Done when

The gate passes. Record the revision, the commands, the results and each skipped check in this file.

## Resume notes

Work revision: the commit that follows `aa10d287608924a7e99a8c99632b074546dd3a64` (seed files). The gate passed on it: the four `test -s` checks and `python3 scripts/check_context.py` (all `ok`).

Commands, results and the runner commit (`56dc16426a2b`) are in `records/seed-check.md`. Summary: the template plan checker gives `0 error(s), 0 note(s)` on the seed. The picker lists `l01-declaration` as ready. `fanout.load_manifest` accepts the wave file. A dry run of the draft declaration in a scratch clone passed the full level (99 test IDs, 0 skipped, verdict `fresh`).

Skipped checks (details and next verification in the record): `fanout.py ready` and `provision` (operator), a run of the four child steps (needs a worker), hosted CI on the template, the PowerShell form of the declaration. The operator must pass `--child-env RALPH_RUNNER` at step 13, so that `l04-verify` finds a runner with `lib/checkpoint.py`.

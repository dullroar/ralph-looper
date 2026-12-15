# Goal: declare the test levels of repo-template

## Ralph loop prompt

Use this prompt for each loop iteration. It has no chat history, so keep it complete.

> You work on plan `test-levels` in this repository. Read `AGENTS.md`, then `plans/test-levels/goal.md` and `plan.md`.
> Open the step file you were given. Work only in the worktree you were given, on its branch.
> Do only that step. Change only the files in `touches`.
> Run the `gate` command. If it fails, find the cause and fix it. Do not weaken or delete the gate.
> When the gate passes, commit. The driver checks the gate and the scope again.
> If you cannot finish, write what remains under "Resume notes" in the step file, and commit.
> If you are blocked, write the reason under "Resume notes". Do not guess.
> Never push, publish, change a remote or change a GitHub setting. Never run `ralph-pusher`.
> Never change a control, the pin, `controls.toml` or a workflow.
> Never write secrets or personal data in any file. Write in Simplified Technical English.

## Goal

This repository is `repo-template`. Every new repository starts as a copy of it. This plan gives the template the declaration of its test levels, `test-levels.toml`, and the guidance for plans that use levels. After this plan, a plan run in the template, and in each repository made from it, can run a focused gate for each step. The driver runs the broader levels. A new repository starts with the same rules.

The facts of the declaration format are in the guide `docs/test-levels.md` of the `ralph-looper` repository. This plan does not copy that guide. The template links to the planner guide of the runner.

## Done when

- `test-levels.toml` exists at the root. `python3 tests/test_levels_parity.py` passes. The full level has the commands of the workflow `.github/workflows/context.yml`, and the test finds a change in either file.
- `plans/for-each-plan/plan.md` has a "Test schedule" section. The step template has a `test_level` comment line and a line that names the tests that prove the step.
- `AGENTS.md` has three short rules about gates and levels, and a link to the runner guide. `docs/ralph-looper.md` and `memory/test-ci-efficiency.md` agree with them.
- A fresh repository made from the head of this plan passes its full level through the runner. The verdict of the evidence check is `fresh`. The existing tests pass.
- Every step of this plan is `done` with evidence.

## Out of scope

- Any repository other than this one. Pushing, publishing, changing a remote or a GitHub setting.
- A change to a control, the pin, `controls.toml` or a workflow job.
- A copy of a script of the runner.
- A change to the gate of an existing plan.

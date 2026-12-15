# Goal: declare the test levels of a repository with a long suite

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
> Never change a control, the pin, `controls.toml`, a workflow or the gate of an existing plan.
> Never write secrets or personal data in any file. Write in Simplified Technical English.

## Goal

The full suite of this repository takes longer than the threshold of the plan `test-scheduling` of `ralph-looper`. Its step gates should stay focused, and the driver should run the broader checks at the right time. This plan adds `test-levels.toml` with a `regression` level and a `full` level, `escalate` rules from the audit, and a parity test against the hosted workflow.

The format of the declaration is in `docs/test-levels.md` of the `ralph-looper` repository. Use the runner in `RALPH_RUNNER`, or `$REPOS_ROOT/ralph-looper`.

## Done when

- `plans/test-levels/records/audit.md` has the base commit, the CI commands, three run times and equal test IDs.
- `test-levels.toml` exists. The validator of the runner passes. The parity test passes. The full level passes and its IDs equal the audit.
- `plans/test-levels/records/declare.md` has the regression command with its time, and the text for the planner about focused gates.
- Every step is `done` with evidence.

## Out of scope

- Any other repository. Pushing, publishing, changing a remote or a GitHub setting.
- A change to a control, the pin, a workflow, a required CI job or the gate of an existing plan.
- A new CI job. A change to a test.

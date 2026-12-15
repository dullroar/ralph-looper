# Goal: declare the test levels of the pilot and measure the gain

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

This repository is the pilot target of the plan `test-scheduling` of `ralph-looper`. It runs its tests through Docker. This plan gives it the declaration of its test levels, `test-levels.toml`, and measures what the new schedule saves. The owner uses the numbers to decide about the other repositories.

The facts of the declaration format are in `docs/test-levels.md` of the `ralph-looper` repository. The three tools of this plan are in `plans/archive/test-scheduling/pilot/` of the runner checkout (`audit.py`, `measure.py`, `probe.py`). They write only in a scratch directory and in their record file. Do not copy them into this repository. Use the runner in `RALPH_RUNNER`, or `$REPOS_ROOT/ralph-looper`.

## Done when

- `plans/test-levels/records/audit.md` has the base commit, the Python version, the CI commands, three run times and equal test IDs.
- `test-levels.toml` exists. The validator of the runner passes. The parity test passes. The full level passes and its test IDs equal the audit.
- `plans/test-levels/records/measure.md` has the counts and the times of both arms. Criterion 7 is met, or the record says why not.
- `plans/test-levels/records/probe.md` shows both faults caught at the planned point and 0 overlaps of exclusive checks.
- `plans/test-levels/records/verify.md` has the verdict `fresh` for the full level on the child head.
- Every step is `done` with evidence.

## Out of scope

- Any other repository. Pushing, publishing, changing a remote or a GitHub setting.
- A change to a control, the pin, a workflow, a required CI job or the gate of an existing plan.
- A new CI job. If the audit finds tests that hosted CI does not run, record the gap. The owner decides.
- A change to a test to make the IDs equal or the report readable. Change only how the runner report is written, as the step `p02-declare` says.

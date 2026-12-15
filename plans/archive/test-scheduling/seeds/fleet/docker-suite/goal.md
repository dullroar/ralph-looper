# Goal: declare the test levels of a repository that tests in Docker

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

The tests of this repository run through `scripts/test_docker.sh`. One run builds an image and uses the Docker daemon of the host, so the full level is `exclusive`. This plan does for this repository what the pilot did for `vips_mcp`: it adds `test-levels.toml` and a parity test, and it makes the test IDs readable if the report is split by logs.

The format of the declaration is in `docs/test-levels.md` of the `ralph-looper` repository.

## Done when

- `plans/test-levels/records/audit.md` says `result: pass` and `ids-equal: yes`, with the base commit, the CI commands and three run times.
- `test-levels.toml` exists. The full level is exclusive. The validator, the parity test and the full check pass. The IDs of the check equal the audit.
- `plans/test-levels/records/declare.md` has the verdict `fresh`.
- Every step is `done` with evidence.

## Out of scope

- Any other repository. Pushing, publishing, changing a remote or a GitHub setting.
- A change to a control, the pin, a workflow, a required CI job, the gate of an existing plan or a test.
- A new CI job.

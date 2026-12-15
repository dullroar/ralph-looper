---
gist: "Read me when: you need the result of the offline check of the child plan seed for repo-template (step 12), or the facts that the seed uses."
---

# Seed check: child plan `test-levels` for `repo-template`

The seed is in `plans/archive/test-scheduling/seeds/repo-template/`. The wave is `plans/archive/test-scheduling/waves/template.tsv`. The seed has `goal.md`, `plan.md`, `loop.yaml` and four steps.

## Revisions

- Runner: `56dc16426a2bf273d76909b516b7e755e3e36411` (the merge of step 11, `11-replay`). It is the base of this step. All runner tools below came from this commit.
- Template base: `7e511d2edb107547b78d27bf742156bc2d579707` (`main` of the local checkout on 2026-12-15). Nothing was changed there. The checks ran in a scratch clone.
- Seed content: `aa10d287608924a7e99a8c99632b074546dd3a64` (the commit that added the seed files in this step).

## Commands and results

All commands ran in a scratch clone of the template at the base, with the seed copied to `plans/test-levels/`. The host was the development laptop (WSL2), Python 3.12.

| # | Command | Result |
| --- | --- | --- |
| 1 | `python3 scripts/plan_preflight.py plans/test-levels` (template script) | `0 error(s), 0 note(s)` |
| 2 | `python3 -I lib/pick_step.py summary plans/test-levels` (runner) | `{"pending": 4}`, exit 10 (steps are pending) |
| 3 | `python3 -I lib/pick_step.py ready plans/test-levels --max 1` (runner) | One ready step: `l01-declaration` |
| 4 | `python3 scripts/build_indexes.py --check` before the first step | `STALE index: plans/AGENTS.md`. Expected: step `l01-declaration` regenerates it as its first action. |
| 5 | `python3 scripts/build_indexes.py`, then `python3 scripts/check_context.py` | All checks `ok` (indexes, plans, links, secrets, forbidden artifacts) |
| 6 | `fanout.load_manifest` on `waves/template.tsv` (called from Python) | One row: `repo-template`, `main`, `test-levels`, `seed`, `seeds/repo-template`, `yes`. No error. |

The template has no `scripts/check_plan.py`, so the fan-out `ready` snapshot runs only the picker. The plan checker of the template is `scripts/plan_preflight.py` and the driver runs it before dispatch (`lib/target_preflight.py`).

## Dry run of the declaration in the scratch clone

To prove the facts in `plan.md`, I wrote a draft `test-levels.toml` in the scratch clone (it is not in the seed). I did not copy it into the seed, because step `l01-declaration` writes it.

| Check | Result |
| --- | --- |
| `python3 -I lib/levels.py validate test-levels.toml` | `levels: ok` |
| `python3 -I lib/checkpoint.py check <clone> test-levels <work> <head> --level full` | `CHECK PASSED`. The five commands took 0.1, 0.2, 0.0, 0.0 and 10.2 seconds. |
| Test IDs read by `ids = "unittest-verbose"` | 99 passed, 0 failed, 0 skipped, 0 duplicate |
| `python3 -I lib/evidence.py status <clone> test-levels <work>` | `verdict fresh: all conditions hold` |

So the template suite is short (about 11 seconds). The seed declares `full` only, as the [rollout](../rollout.md) says for a short suite. The test count of 99 is the value at the base. The final check of step `l04-verify` records its own count.

## Facts that the seed uses

- The driver runs each command of a level with `bash -c`, alone. So each command of the declaration stands alone.
- The workflow differs from the local gate in three ways: the `PATH=` prefix for the pinned controls, the flag `-v` of `unittest`, and `--report` of the controls command. The seed names exactly these three in the parity test.
- Two workflow commands run only in hosted CI: `secret_guard.py --range` and the step that writes the controls directory to `GITHUB_PATH`. They are `ci_only`.

## Skipped checks and remaining risk

| Not run | Reason | Remaining risk | Next verification |
| --- | --- | --- | --- |
| `lib/fanout.py ready` and `provision` | The operator runs them with `REPOS_ROOT` and `RALPH_WORK` (agents never run them). | A rule of `ready` that I did not read could fail on the real checkout. | Step 13: the operator runs `ready` for the wave `template`. |
| The four child steps | They need a worker. The seed was not run. | A gate command can fail for a reason that the dry run did not show, for example the parity test of `l01`. | Step 13: the child run, and the full check of `l04-verify`. |
| Hosted CI on the template | Nothing is pushed. | The workflow is not changed by the child plan, but the new test runs in it. | Step 13: hosted CI on the exact head before the pull request is merged. |
| The PowerShell shell | The template declaration uses Bash commands only. | A user of PowerShell cannot run the `full` level with `--shell pwsh`. | The owner decides in step 17 if the template needs a PowerShell form. |
| `l04-verify` needs a runner checkout with `lib/checkpoint.py` | The checkout at `REPOS_ROOT` may be older than the plan head. | The step blocks, and does not guess. | Step 13: the operator passes `--child-env RALPH_RUNNER` with a runner at the published commit. |

---
gist: "Read me when: you declare test levels in repo-template, or you change the test schedule text of the plan templates and the agent rules."
---

# Plan: declare the test levels of repo-template

This file is the high-level plan. The detail is in `steps/`. Every step is self-contained. Read this file for the shared facts.

## Approach

A step gate proves the change of its step. A broader check runs at the right time, and the driver runs it. A repository tells the driver which checks to run in one file, `test-levels.toml`. This plan adds the file to the template, the planning text that uses it, and three short agent rules. A new repository then starts with the same schedule.

The template suite is short: it ran 99 tests in about 10 seconds on the development host. So the template declares the `full` level only. It has no `regression` level. The gates of existing plans stay as they are.

## Facts

- The runner is `ralph-looper`. Its planner guide is `https://github.com/dullroar/ralph-looper/blob/main/docs/planning.md#the-test-schedule`. The declaration guide is `docs/test-levels.md` in that repository. Link to the planner guide. Do not copy it.
- Hosted CI runs one job, `context`, in `.github/workflows/context.yml`. The local gate is the code block in the section "Local and hosted verification" of `AGENTS.md`. The `full` level has the commands of the workflow. Two commands run only in hosted CI (`secret_guard.py --range` and the step that puts the controls on `GITHUB_PATH`). They are `ci_only`.
- The driver runs each command of a level with `bash -c`, one command at a time, in a worktree of the commit. So a command cannot use a shell variable from an earlier command. Write each command so that it stands alone.
- The `unittest` run uses `-v` in the declaration (`ids = "unittest-verbose"`). The workflow runs it without `-v`. The parity test ignores that one flag. The same is true for `--report` of the controls command and for the `PATH=` prefix that finds the pinned controls. The test names these three differences. It allows no other.
- A TOML literal string `'''...'''` holds a command that has both quote marks. A literal string can end with one or two quote marks before the closing `'''`.
- Validate the declaration with the runner, not with a copy of its code. In a step, the parity test reads the file with `tomllib` and checks the keys that it uses. Step `l04-verify` runs the validator of the runner.
- Never change `.github/workflows/`, `controls.toml` or `scripts/controls-requirements.txt`.

## Steps

| Step | Goal | Depends on |
| --- | --- | --- |
| [l01-declaration](./steps/l01-declaration.md) | `test-levels.toml` and a parity test against the workflow. | none |
| [l02-plan-templates](./steps/l02-plan-templates.md) | A "Test schedule" section and the `test_level` line in the plan templates. | l01 |
| [l03-rules](./steps/l03-rules.md) | Three rules in `AGENTS.md`. Update `docs/ralph-looper.md` and the memory file. | l02 |
| [l04-verify](./steps/l04-verify.md) | A fresh repository from the plan head passes its full level. The verdict is `fresh`. | l03 |

## Parallelism

None. Each gate runs `scripts/check_context.py`, so the plan preflight does not let two of these steps be ready together. The steps run one after the other. Use `jobs: 1`.

Run `python3 scripts/plan_preflight.py plans/test-levels` before the first run. It must pass.

## Risks

- **The declaration and the workflow drift apart.** `tests/test_levels_parity.py` compares them in each run of the suite. A change to the workflow without the declaration fails the test.
- **A new check in the workflow is not in the declaration.** The parity test fails. Add the command to the declaration. Do not add it to `ci_only` to make the test pass, unless the command runs only in hosted CI.
- **A step changes the declaration.** The driver then owes the `full` level for that step. This is the rule of the runner, not an extra step.
- **The test IDs cannot be read.** `ids = "unittest-verbose"` needs the verbose output of the runner. If `suite_ids.py` reports `inventory does not match the suite summary`, record the line in "Resume notes" of `l04-verify` and set the step `blocked`. Do not change a test to fix this. The owner decides.
- **A fresh repository skips a smoke test.** Two tests skip when the history of the template is not there. A clone of the plan head has it. Record each skip in the record of `l04-verify`.

---
gist: "Read me when: you declare the test levels of a repository with a long suite, or you read the shared facts of this child plan."
---

# Plan: declare the regression and full levels

This file is the high-level plan. The detail is in `steps/`. Every step is self-contained. Read this file for the shared facts.

## Approach

A step gate proves the change of its step. A broader check runs at the right time, and the driver runs it. The repository tells the driver which checks to run in one file, `test-levels.toml`. This plan adds the file, a parity test and two records. The full suite is long, so a `regression` level gives a fast check between merges, and `escalate` rules ask for the full level when a step changes something that other tests depend on.

## Facts

- The runner is in `RALPH_RUNNER`, or `$REPOS_ROOT/ralph-looper`. Check that `lib/levels.py`, `lib/checkpoint.py`, `lib/evidence.py`, `lib/suite_ids.py` and `plans/archive/test-scheduling/pilot/audit.py` exist there. If one is missing, set the step `blocked`. Do not use another tool in its place.
- Read `RALPH_RUNNER`, `REPOS_ROOT` and `RALPH_WORK` with `env`. Write the literal path in each later command. The agent allowlist can refuse a command that expands a variable, and `ls`, `mkdir` or `cd` outside this worktree. `python3 <literal path>/plans/archive/test-scheduling/pilot/audit.py ...` is allowed. A refused command is not a refused Bash: use the allowed form before you report `blocked`.
- The audit tool reads the committed state. If the repository has `scripts/build_indexes.py`, run it and commit before the audit, or the container checks can fail on a stale index.
- The driver runs each command of a level with `bash -c`, one command at a time. Write each command so that it stands alone.
- The runner does not skip a `ci_only` command. A command that runs only in hosted CI goes in `ci_only` and not in `commands`.
- A tool never changes `test-levels.toml` of this repository. Record a time or a command from a run. Do not invent one.
- Write each record file with the Write tool if `cp` from a scratch directory is refused. Use `<scratch>` and `<runner>` in a record, not a personal path.
- Take each command from the audit of this repository. Do not copy a command from another repository.

## Steps

| Step | Goal | Depends on |
| --- | --- | --- |
| [f01-audit](./steps/f01-audit.md) | Base commit, CI commands, three run times and equal test IDs. | none |
| [f02-declare](./steps/f02-declare.md) | `test-levels.toml`, the parity test, the full check on the head and the verdict `fresh`. | f01 |

## Parallelism

None. Each gate runs `scripts/check_context.py` where the repository has it. Use `jobs: 1`.

Run `python3 scripts/plan_preflight.py plans/test-levels` before the first run. It must pass.

## Risks

- **The three ID lists differ.** Set `f01-audit` `blocked` and write the differences. The owner decides.
- **The report is split by logs.** The audit says `report-split: yes`. Record it. `f02-declare` gives the runner report a buffer in the suite command and runs the audit again.
- **No fast regression command.** Declare only `full` and write `regression: none` with the reason.
- **An `escalate` command fails on the base commit.** Do not add the rule. Write the reason in the declare record.

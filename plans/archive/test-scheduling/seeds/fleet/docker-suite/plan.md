---
gist: "Read me when: you declare the test levels of a repository that tests in Docker, or you read the shared facts of this child plan."
---

# Plan: declare the levels of a Docker suite

This file is the high-level plan. The detail is in `steps/`. Every step is self-contained. Read this file for the shared facts.

## Approach

The repository gets `test-levels.toml`, a parity test and two records. The full level runs the Docker suite and is `exclusive`: only one such check runs on the host at a time. A `regression` level exists only if the audit finds a host-side command that does not need Docker and is fast.

## Facts

- The runner is in `RALPH_RUNNER`, or `$REPOS_ROOT/ralph-looper`. Check that `lib/levels.py`, `lib/checkpoint.py`, `lib/evidence.py`, `lib/suite_ids.py` and `plans/archive/test-scheduling/pilot/audit.py` exist there. If one is missing, set the step `blocked`.
- Read `RALPH_RUNNER`, `REPOS_ROOT` and `RALPH_WORK` with `env`. Write the literal path in each later command. The agent allowlist can refuse a command that expands a variable, and `ls`, `mkdir` or `cd` outside this worktree. A refused command is not a refused Bash.
- The Docker daemon must run. If it does not, set the step `blocked` and write `Missing permission or path: docker`.
- The audit tool reads the committed state. If the repository has `scripts/build_indexes.py`, run it and commit before the audit. The pilot failed its first audit on a stale index.
- If the IDs come from `unittest-verbose`, the IDs must match the summary of the suite. In the pilot, logs of the server interleaved with the report: 41 IDs were read and the summary said 51. The audit says `report-split: yes` then. Step `f02-declare` writes the runner report to its own stream or file and prints it after the suite. Same discovery, same exit status, same outer command. A target with a clean report keeps its command.
- The driver runs each command of a level with `bash -c`, one command at a time. Write each command so that it stands alone.
- The runner does not skip a `ci_only` command. The pilot failed its first full check because `secret_guard.py --range` was in `commands`. A command that runs only in hosted CI goes in `ci_only`.
- Use `<scratch>` and `<runner>` in a record, not a personal path. Write a record with the Write tool if `cp` is refused.
- Take each command from the audit of this repository. Do not copy a command from another repository.

## Steps

| Step | Goal | Depends on |
| --- | --- | --- |
| [f01-audit](./steps/f01-audit.md) | Base commit, CI commands, three run times and the IDs (or `report-split: yes`). | none |
| [f02-declare](./steps/f02-declare.md) | Declaration, parity test, report fix if needed, the full check and the verdict `fresh`. | f01 |

## Parallelism

None. Each step uses the Docker daemon. Use `jobs: 1`. Run `python3 scripts/plan_preflight.py plans/test-levels` before the first run. It must pass.

## Risks

- **The three ID lists differ.** Set `f01-audit` `blocked`. The owner decides.
- **The report fix needs a file outside `touches`.** Set `f02-declare` `blocked` and name the file. An orchestrator amends `touches`.
- **Hosted CI does not run all tests.** Record the gap in the audit notes. Do not add a CI job.

---
id: p02-declare
status: pending
depends_on: [p01-audit]
touches:
  - test-levels.toml
  - tests/test_levels_parity.py
  - scripts/test_docker.sh
  - plans/test-levels/records/audit.md
  - plans/test-levels/records/declare.md
  - plans/test-levels/steps/p02-declare.md
lane: none
requirements: [R2]
gate: test -s test-levels.toml && python3 tests/test_levels_parity.py && grep -q '^result: pass$' plans/test-levels/records/audit.md && grep -q '^ids-equal: yes$' plans/test-levels/records/audit.md && grep -q '^validator: ok$' plans/test-levels/records/declare.md && grep -q '^full-level: passed$' plans/test-levels/records/declare.md && grep -q '^ids-equal-to-audit: yes$' plans/test-levels/records/declare.md && grep -Eq '^runner-commit: [0-9a-f]{40}$' plans/test-levels/records/declare.md && python3 scripts/build_indexes.py --check && python3 scripts/plan_preflight.py plans/test-levels && python3 scripts/check_context.py && git diff --check
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Declare the test levels and test them against the workflow

## Change

- Find the runner as in `p01-audit`. Check `lib/levels.py`, `lib/checkpoint.py`, `lib/evidence.py` and `lib/suite_ids.py`.
- `test-levels.toml` (new, at the root). Take each command from the audit record and from the hosted workflow. Do not invent a command.
  - `schema_version = 1`.
  - `[levels.full]`: the Docker suite. `exclusive = true`. `ids = "unittest-verbose"`. `timeout_minutes`: three times the median of the audit, and at least 30. `ci_workflow` names the workflow file. Write each command so that it stands alone. Add `ci_only` for each workflow command that runs only in hosted CI.
  - `[levels.regression]`: only if the audit found a command that runs on the host without Docker and finishes in a short time. Record the time. If there is none, declare no regression level and write `regression: none` in the declare record.
  - `[[escalate]]` rules, each with a `reason`, from the facts of the audit: shared fixtures (with `compare_ids = true`), test discovery, the files that build the test image, and the security controls. Each path that names a file must exist. A command of a rule must pass on the base commit.
- `tests/test_levels_parity.py` (new). Standard library only (`tomllib`, `re`, `unittest`, `pathlib`). Do not import code from the runner. It checks the keys that it uses, compares the commands of the workflow with the full level after the known differences (name each one in the test), and checks that each `escalate` file path exists. Test the comparison with a changed copy in memory: a changed, a new and a removed workflow command. Each one must be found.
- Report split. If the audit says `report-split: yes`, change `scripts/test_docker.sh` (or the script that the suite uses) so that the runner report goes to its own stream or file and is printed after the suite finishes. Keep the same discovery, the same exit status and the same outer command. Change no test. If another file is needed, set this step `blocked` and name the file. An orchestrator amends `touches`.
- Run the audit again with the same command as in `p01-audit`. Copy the new record over `plans/test-levels/records/audit.md` with the same `## Notes` section. It must say `ids-equal: yes` and `result: pass`.
- Write `plans/test-levels/records/declare.md`. Front matter has a `gist` key: "Read me when: you need the result of the declaration check of the pilot." Then these lines, each alone. Write a line only after you proved it.
  - `runner-commit: <40-character commit of the runner>`
  - `validator: ok` after `python3 -I <runner>/lib/levels.py validate test-levels.toml` prints `levels: ok`.
  - `full-level: passed` after `python3 -I <runner>/lib/checkpoint.py check . test-levels <scratch>/rt/test-levels <head> --level full` ends with `CHECK PASSED`. Commit your work first, so that `<head>` has the files.
  - `ids-equal-to-audit: yes` after `python3 -I <runner>/lib/suite_ids.py compare <audit IDs> <check IDs>` exits 0. The check stores its IDs in `ids/` of its work directory.
  - `regression: <command and seconds, or none>`
  Add the commands that you ran and the time of each.

## Do not change

- `.github/workflows/`, `controls.toml`, the pin, the gate and any existing plan.
- Any test. Any file outside `touches`.

## Already done by earlier steps

- p01: the audit record with the base commit, the CI commands, three run times and the IDs (or `report-split: yes`).

## Done when

- The gate passes.
- Record the revision, the commands, the results and each skipped check in "Resume notes".

## Record

Set `status: done`. Fill `evidence` with the gate command, the result and the date.
If you cannot finish, write "Resume notes" below. Keep the status `in_progress`.

Worker note (orchestrator): read `RALPH_RUNNER`, `REPOS_ROOT` and `RALPH_WORK` with `env` or `python3 -c "import os; print(os.environ.get('RALPH_RUNNER'))"`, then write the literal path into each later command. The agent allowlist refuses `printenv`, commands that expand a variable such as `$RALPH_RUNNER`, and `ls`, `mkdir` or `cd` on paths outside this worktree. `python3 <literal path>/plans/archive/test-scheduling/pilot/<tool>.py ...` is allowed, and the tools make their own scratch directories. A refused command is not a refused Bash: try the allowed form before you report `blocked`.

## Resume notes

(none)

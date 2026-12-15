---
id: f02-declare
status: pending
depends_on: [f01-audit]
touches:
  - test-levels.toml
  - tests/test_levels_parity.py
  - scripts/test_docker.sh
  - plans/test-levels/records/audit.md
  - plans/test-levels/records/declare.md
  - plans/test-levels/steps/f02-declare.md
lane: none
requirements: [R2]
gate: test -s test-levels.toml && python3 tests/test_levels_parity.py && grep -q '^exclusive = true' test-levels.toml && ((grep -q '^result: pass$' plans/test-levels/records/audit.md && grep -q '^ids-equal: yes$' plans/test-levels/records/audit.md) || (grep -q '^result: fail (ids not read)$' plans/test-levels/records/audit.md && grep -q '^ids: none$' plans/test-levels/records/declare.md && grep -q '^ids-reason: .' plans/test-levels/records/declare.md)) && grep -q '^validator: ok$' plans/test-levels/records/declare.md && grep -q '^full-level: passed$' plans/test-levels/records/declare.md && (grep -q '^ids-equal-to-audit: yes$' plans/test-levels/records/declare.md || (grep -q '^ids: none$' plans/test-levels/records/declare.md && grep -q '^ids-reason: .' plans/test-levels/records/declare.md)) && grep -q '^verdict: fresh$' plans/test-levels/records/declare.md && grep -Eq '^runner-commit: [0-9a-f]{40}$' plans/test-levels/records/declare.md && grep -q '^regression: ' plans/test-levels/records/declare.md && (test ! -f scripts/build_indexes.py || python3 scripts/build_indexes.py --check) && python3 scripts/plan_preflight.py plans/test-levels && (test ! -f scripts/check_context.py || python3 scripts/check_context.py) && git diff --check
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Declare the levels, fix the report if needed and check the head

## Change

- Bash works. `docker` is not on the allowlist, so a direct `docker ...` call is refused; that refusal is for that command only. Run the suite as `bash scripts/test_docker.sh`, or through the audit tool with `python3 -I <runner>/...`. A refused command is not a refused Bash: try the next command.
- This repository may lack `scripts/build_indexes.py`, `scripts/check_context.py` or `plans/AGENTS.md`. Run a script only if it exists; the gate does the same. Create no `plans/AGENTS.md`. A `python3 -I` call with a literal path outside this worktree is allowed. To list or read files there, use the Glob and Read tools, not `ls` or `cat`.
- Find the runner as in `f01-audit`. Check `lib/levels.py`, `lib/checkpoint.py`, `lib/evidence.py` and `lib/suite_ids.py`.
- `test-levels.toml` (new, at the root). Take each command from the audit and from the hosted workflow.
  - `schema_version = 1`.
  - `[levels.full]`: the Docker suite and the other commands of the workflow. `exclusive = true`. `ids` from the audit. `timeout_minutes`: three times the median, at least 30. `ci_workflow` names the workflow file. A command that runs only in hosted CI goes in `ci_only`, not in `commands`.
  - `[levels.regression]`: only a host-side command that runs without Docker and is fast. Record its time. If there is none, declare no regression level and write `regression: none`.
  - `[[escalate]]` rules, each with a `reason`: shared fixtures (`compare_ids = true`), test discovery, the files that build the test image, and security controls. Each file path must exist. A rule command must pass on the base commit.
- `tests/test_levels_parity.py` (new). Standard library only. Do not import runner code. It checks the keys that it uses, compares the workflow commands with the full level after the known differences (name each one), and checks that each `escalate` file path exists. Test the comparison with a changed copy in memory: a changed, a new and a removed workflow command.
- Report split. If the audit says `report-split: yes`, change `scripts/test_docker.sh` so that the runner report goes to its own stream or file and prints after the suite. Keep the same discovery, exit status and outer command. Change no test. If another file is needed, set this step `blocked` and name the file.
- Run the audit again with the same command as in `f01-audit`. Copy the record over `plans/test-levels/records/audit.md` with the same `## Notes`. It must say `ids-equal: yes` and `result: pass`.
- pytest. Set `ids = "pytest-verbose"` and keep `-v` in the suite command. In a Docker script, add `-v` to its pytest call in `scripts/test_docker.sh` (only that flag) and run the audit again with `--ids pytest-verbose`; replace the audit record. If one run of the suite prints more than one pytest summary line (two pytest calls), the IDs cannot come from one log: set no `ids`, and write `ids: none` and `ids-reason: <one sentence>` in place of `ids-equal-to-audit: yes`.
- No IDs from one log. If the suite prints two pytest summaries (two pytest calls), or its runner prints no per-test lines and the script has no verbosity flag to add, the IDs cannot come from one log. Then change no script and no test: set no `ids`, write `ids: none` and `ids-reason: <one sentence>` in place of `ids-equal-to-audit: yes`, and keep the audit record (`result: fail (ids not read)`); the gate accepts that pair.
- Write `plans/test-levels/records/declare.md` with a `gist` key in the front matter, then these lines. Write a line only after you proved it.
  - `runner-commit: <40-character commit of the runner>`
  - `validator: ok` after `python3 -I <runner>/lib/levels.py validate test-levels.toml` prints `levels: ok`.
  - `full-level: passed` after `python3 -I <runner>/lib/checkpoint.py check . test-levels <scratch>/rt/test-levels <head> --level full` ends with `CHECK PASSED`. Commit first.
  - `ids-equal-to-audit: yes` after `python3 -I <runner>/lib/suite_ids.py compare <audit IDs> <check IDs>` exits 0.
  - `verdict: fresh` after `python3 -I <runner>/lib/evidence.py status . test-levels <scratch>/rt/test-levels` prints `verdict fresh`.
  - `regression: <command and seconds, or none>`
- Add the commands, their times and each skipped check with its reason and next check. Hosted CI on the exact head is not run here.

## Do not change

- `.github/workflows/`, `controls.toml`, the pin, the gate and any existing plan. Any test. Any file outside `touches`.

## Done when

- The gate passes. Record the revision, the commands, the results and each skipped check in "Resume notes".

## Record

Set `status: done`. Fill `evidence` with the gate command, the result and the date.
If you cannot finish, write "Resume notes" below. Keep the status `in_progress`.

## Resume notes

(none)

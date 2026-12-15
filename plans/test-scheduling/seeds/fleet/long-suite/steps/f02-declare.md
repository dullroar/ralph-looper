---
id: f02-declare
status: pending
depends_on: [f01-audit]
touches:
  - test-levels.toml
  - plans/test-levels/records/audit.md
  - tests/test_levels_parity.py
  - plans/test-levels/records/declare.md
  - plans/test-levels/steps/f02-declare.md
lane: none
requirements: [R2]
gate: test -s test-levels.toml && python3 tests/test_levels_parity.py && grep -q '^validator: ok$' plans/test-levels/records/declare.md && grep -q '^full-level: passed$' plans/test-levels/records/declare.md && (grep -q '^ids-equal-to-audit: yes$' plans/test-levels/records/declare.md || (grep -q '^ids: none$' plans/test-levels/records/declare.md && grep -q '^ids-reason: .' plans/test-levels/records/declare.md)) && grep -q '^verdict: fresh$' plans/test-levels/records/declare.md && grep -Eq '^runner-commit: [0-9a-f]{40}$' plans/test-levels/records/declare.md && grep -q '^regression: ' plans/test-levels/records/declare.md && (test ! -f scripts/build_indexes.py || python3 scripts/build_indexes.py --check) && python3 scripts/plan_preflight.py plans/test-levels && (test ! -f scripts/check_context.py || python3 scripts/check_context.py) && git diff --check
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Declare the levels, test them against the workflow and check the head

## Change

- Bash works. `docker` is not on the allowlist, so a direct `docker ...` call is refused; that refusal is for that command only. Run the suite as `bash scripts/test_docker.sh`, or through the audit tool with `python3 -I <runner>/...`. A refused command is not a refused Bash: try the next command.
- This repository may lack `scripts/build_indexes.py`, `scripts/check_context.py` or `plans/AGENTS.md`. Run a script only if it exists; the gate does the same. Create no `plans/AGENTS.md`. A `python3 -I` call with a literal path outside this worktree is allowed. To list or read files there, use the Glob and Read tools, not `ls` or `cat`.
- Find the runner as in `f01-audit`. Check `lib/levels.py`, `lib/checkpoint.py`, `lib/evidence.py` and `lib/suite_ids.py`.
- `test-levels.toml` (new, at the root). Take each command from the audit record and from the hosted workflow.
  - `schema_version = 1`.
  - `[levels.full]`: the commands of the hosted workflow. `ids` from the audit. `timeout_minutes`: three times the median of the audit, at least 30. `ci_workflow` names the workflow file. Put each command that runs only in hosted CI in `ci_only`, and not in `commands`.
  - `[levels.regression]`: a command that runs on the host, finishes in a short time and covers the main code. Record its time. If there is none, declare no regression level and write `regression: none` with the reason.
  - `[[escalate]]` rules, each with a `reason`: shared fixtures (with `compare_ids = true`), test discovery and configuration, test infrastructure and security controls. Each path that names a file must exist. A rule that has a command must pass it on the base commit.
- `tests/test_levels_parity.py` (new). Standard library only. Do not import runner code. It checks the keys that it uses, compares the commands of the workflow with the full level after the known differences (name each one in the test), and checks that each `escalate` file path exists. Test the comparison with a changed copy in memory: a changed, a new and a removed workflow command. Each one must be found.
- Report split. If the audit says `report-split: yes`, logs of the suite break the runner report. Keep the same discovery and give the report a buffer that prints after the suite: `python3 -c "import io,sys,unittest; s=io.StringIO(); r=unittest.TextTestRunner(stream=s,verbosity=2).run(unittest.defaultTestLoader.discover('<start dir>', pattern='<pattern>')); sys.stdout.write(s.getvalue()); sys.exit(not r.wasSuccessful())"`, with the environment prefix of the documented command (for example `PYTHONPATH=src`). Do not drop a stream with `2>/dev/null`. Run the audit tool again with that command and replace `plans/test-levels/records/audit.md` with its record. The parity test names this as a known difference from the workflow command.
- pytest. Set `ids = "pytest-verbose"` and keep `-v` in the suite command. In a Docker script, add `-v` to its pytest call in `scripts/test_docker.sh` (only that flag) and run the audit again with `--ids pytest-verbose`; replace the audit record. If one run of the suite prints more than one pytest summary line (two pytest calls), the IDs cannot come from one log: set no `ids`, and write `ids: none` and `ids-reason: <one sentence>` in place of `ids-equal-to-audit: yes`.
- Write `plans/test-levels/records/declare.md`. Front matter has a `gist` key. Then these lines, each alone. Write a line only after you proved it.
  - `runner-commit: <40-character commit of the runner>`
  - `validator: ok` after `python3 -I <runner>/lib/levels.py validate test-levels.toml` prints `levels: ok`.
  - `full-level: passed` after `python3 -I <runner>/lib/checkpoint.py check . test-levels <scratch>/rt/test-levels <head> --level full` ends with `CHECK PASSED`. Commit first, so that `<head>` has the files.
  - `ids-equal-to-audit: yes` after `python3 -I <runner>/lib/suite_ids.py compare <audit IDs> <check IDs>` exits 0.
  - `verdict: fresh` after `python3 -I <runner>/lib/evidence.py status . test-levels <scratch>/rt/test-levels` prints `verdict fresh`.
  - `regression: <command and seconds, or none>`
- Add a section `## Planner text`: two sentences that tell a planner of this repository to keep step gates focused and to name the shared fixtures. The owner may copy them to the plan template.
- Add the commands that you ran and the time of each. Name each check that you skipped, why, and the next check. Hosted CI on the exact head is not run here.

## Do not change

- `.github/workflows/`, `controls.toml`, the pin, the gate and any existing plan.
- Any test. Any file outside `touches`.

## Already done by earlier steps

- f01: the audit record with the base commit, the CI commands, three run times and the IDs.

## Done when

- The gate passes.
- Record the revision, the commands, the results and each skipped check in "Resume notes".

## Record

Set `status: done`. Fill `evidence` with the gate command, the result and the date.
If you cannot finish, write "Resume notes" below. Keep the status `in_progress`.

## Resume notes

(none)

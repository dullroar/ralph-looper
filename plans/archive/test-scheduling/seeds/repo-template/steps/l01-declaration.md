---
id: l01-declaration
status: pending
depends_on: []
touches:
  - test-levels.toml
  - tests/test_levels_parity.py
  - plans/AGENTS.md
  - plans/test-levels/steps/l01-declaration.md
lane: none
gate: python3 tests/test_levels_parity.py && python3 scripts/build_indexes.py --check && python3 scripts/plan_preflight.py plans/test-levels && python3 scripts/check_context.py && git diff --check
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Declare the test levels of the template and test them against the workflow

## Change

- Run `python3 scripts/build_indexes.py` first. It lists the plan `test-levels` in `plans/AGENTS.md`.
- `test-levels.toml` (new, at the root). Take each command from the code block of "Local and hosted verification" in `AGENTS.md` and from `.github/workflows/context.yml`. Do not invent a command.
  - `schema_version = 1`.
  - Only `[levels.full]`. No `regression` level: the suite is short.
  - `commands`, in this order. Each command stands alone.
    1. `python3 scripts/secret_guard.py --tracked`
    2. The controls check: `PATH="$(python3 -c 'from scripts.check_context import pinned, ensure_environment; print(ensure_environment(*pinned()).parent)'):$PATH" python3 -m deterministic_controls check --root . --profile ci --format json`
    3. `python3 scripts/plan_preflight.py --all`
    4. The same `PATH=` prefix, then `python3 -c 'import deterministic_controls'`
    5. The same `PATH=` prefix, then `python3 -m unittest discover -v -s tests`
  - Write the commands with a TOML literal string `'''...'''` where they have both kinds of quote mark. Check that `python3 -c 'import deterministic_controls'` keeps its single quotes.
  - `timeout_minutes = 30`, `ids = "unittest-verbose"`, `ci_workflow = ".github/workflows/context.yml"`.
  - `ci_only`: the prefix `python3 scripts/secret_guard.py --range` and the prefix of the workflow step that writes the controls directory to `GITHUB_PATH` (it starts with `python3 -c 'from scripts.check_context import pinned, ensure_environment; print(ensure_environment(*pinned()).parent)' >>`).
  - `[[escalate]]` rules, each with a `reason`, all `level = "full"`:
    - shared fixtures: `tests/fixtures/**`, with `compare_ids = true`
    - security controls: `scripts/secret_guard.py`
    - the shim and the pinned controls: `scripts/check_context.py`, `scripts/controls-requirements.txt`, `controls.toml`
    - workflows: `.github/workflows/**`
  - Add a comment above `[levels.full]`: the commands are the local gate of `AGENTS.md`, `scripts/check_context.py` is not listed because the controls check runs the same `ci` profile, and the workflow differs in three known ways (see the parity test).
- `tests/test_levels_parity.py` (new). Use the standard library only (`tomllib`, `re`, `unittest`, `pathlib`). It must run as `python3 tests/test_levels_parity.py` and be found by `unittest discover`. Do not import code from the runner.
  - Read `test-levels.toml` and check: `schema_version` is `1`, `levels.full.commands` is a non-empty list of strings, and every `escalate` rule has `reason`, `paths` and `level`.
  - Read the workflow as text. Take the `run:` commands of the job `context`, also the ones in a `run: |` block.
  - Compare. Each workflow command must be in the full level, or start with a `ci_only` entry. Each full command must be in the workflow. Compare after one normalization of both sides: remove the leading `PATH="$(...):$PATH" ` prefix, remove the flag `-v` of the `unittest` command, and remove ` --report "$RUNNER_TEMP/controls.json"`. Allow no other difference.
  - Test the comparison with a changed copy of each file, in memory: a changed workflow command, a new workflow command, a removed workflow command, an added, a removed and an altered declared command, and an empty `ci_only`. Each one must be found. The real files must pass.
  - Test that every `escalate` path pattern that names a file (no `*`) exists in the repository, so a renamed script does not leave a dead rule.

## Do not change

- `.github/workflows/`, `controls.toml`, `scripts/controls-requirements.txt` and the gate.
- Files outside `touches`.

## Already done by earlier steps

- None. This is the first step.

## Done when

- The gate passes.
- `python3 -m unittest discover -v -s tests` passes. The new test file is in the list.
- Record the revision, the commands and the results in "Resume notes".

## Record

Set `status: done`. Fill `evidence` with the gate command, the result and the date.
If you cannot finish, write "Resume notes" below. Keep the status `in_progress`.

## Resume notes

(none)

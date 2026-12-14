---
id: 09-own-levels
status: done
depends_on: [01-levels]
touches:
  - test-levels.toml
  - tests/test_levels_parity.py
lane: none
gate: python3 -I lib/levels.py validate test-levels.toml && python3 tests/test_levels_parity.py && python3 tests/test_runner_inventory.py && python3 scripts/check_context.py
claimed_by: claude claude-sonnet-5-5
claimed_at: "2026-12-14T23:03:00Z"
evidence: gate passed 2026-12-14 (driver-verified)
---

# Declare the test levels of this repository

## Change

Write `test-levels.toml` for `ralph-looper`. Take each command from `.github/workflows/context.yml` and `memory/test-ci-efficiency.md`. Do not invent a command.

- Full: the commands of the jobs `controls`, `check`, `runner-python` (both groups and the PowerShell review replay) and `runner-mixed`. Set `exclusive = true`: the shell suites start drivers and are sensitive to load.
- Regression: `python3 scripts/run_runner_tests.py default`.
- `escalate` rules, each with a reason: both drivers and `lib/agents.sh` (the shell suites), `scripts/secret_guard.py` and the hooks (security controls), `scripts/run_runner_tests.py` and `tests/test_runner_inventory.py` (test discovery, with `compare_ids`), `tests/fixtures/**` and `tests/fake-agent.sh` (shared fixtures, with `compare_ids`), `.github/workflows/**`, `controls.toml` and `scripts/controls-requirements.txt` (test infrastructure).
- A `[[contract]]` rule for the step front matter: `lib/pick_step.py`, with the consumers `repo-template` and `deterministic-controls`.

Write `tests/test_levels_parity.py`: read the workflow as text and require that each `run:` command of the required jobs is in the full level or starts with a `ci_only` entry, and that the full level has no command that the workflow does not run. Test the comparison with a changed copy of each file.

## Do not change

The workflow. The runner groups. The gate.

## Done when

The gate passes. Record the revision, the commands, the results and each skipped check in this file.

## Resume notes

Work revision: `7b49756`. The gate passed on it: `lib/levels.py validate` (ok), `tests/test_levels_parity.py` (8 tests ok), `tests/test_runner_inventory.py` (ok), `scripts/check_context.py` (ok).

Skipped checks: the shell suites, the PowerShell suites and the runner groups. They are not in the gate, and this step changes no driver. `pwsh` was absent on the host, so the PowerShell parts of the full level were not run. Remaining risk: the declared full commands were compared with the workflow as text, not run. Next verification: step 20 runs the full level on the plan head.

Note: the `[[contract]]` check is `python3 tests/test_explain_batch.py`, the existing test of `lib/pick_step.py`. No dedicated contract test exists. The owner may name a better one.

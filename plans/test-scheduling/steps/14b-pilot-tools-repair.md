---
id: 14b-pilot-tools-repair
status: pending
depends_on: [14-pilot-seed]
touches:
  - plans/test-scheduling/pilot/common.py
  - plans/test-scheduling/pilot/measure.py
  - plans/test-scheduling/pilot/probe.py
  - tests/test_pilot_tools.py
lane: none
gate: python3 tests/test_pilot_tools.py && python3 scripts/check_context.py
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Make the pilot tools leave the target's declaration and tests intact

## Why

The orchestrator added this step during the run. The pilot child in `vips_mcp` ran `measure.py` and `probe.py` from step 14. No run finished. The tools changed the target in ways that its own tests reject:

1. The tools wrote a fixture plan without regenerating `plans/AGENTS.md`, and wrote the absolute path of their counter into tracked files. The operator fixed this in commit `7ccc282` (`count_cmd`, `refresh_indexes`). Keep that fix.
2. The full arm runs `git rm test-levels.toml`. The new arm writes its own `test-levels.toml` (`declaration_text`) without `ci_workflow`, `ci_only` and the `escalate` rules of the target. The pilot child added `tests/test_levels_parity.py`, which reads the real declaration. So the target suite fails in every clone (`FileNotFoundError` in the full arm, `KeyError: 'ci_workflow'` in the new arm).

A tool must not weaken or break a test of the target. The measurement must use the target as it is.

## Change

In `plans/test-scheduling/pilot/`:

- **Never change `test-levels.toml` of the target**, in any arm or probe, except where a probe needs other level commands (the exclusive probe). There, keep every key of the target declaration and change only the commands of the level that the probe runs.
- **Full arm = the old runner.** Criterion 1 of the plan defines the baseline as "the old runner with the full command in each gate". Make a scratch clone of the runner at the commit before this plan, `2791d4af56684bdeb22976959b17341b9b688ea6` (add `--baseline-commit`, with this default; check that the commit exists). Run the full arm with that driver. It ignores `test-levels.toml`. Keep the counter (`count_cmd('full')`) in the step gates: gates are in the fixture plan, not in the declaration.
- **New arm = the new runner and the target declaration as it is.** Count the runs of each level from the evidence records of the driver (`evidence_rows`), by level and kind (escalation, checkpoint, acceptance). Do not add counter commands to the declaration. The fixture file must match an `escalate` rule of the target declaration. If it does not, exit with an error that names the file and the rules.
- **The probe** uses the target declaration for the fixture fault and the cross fault, in the same way. `regression_every` comes from the fixture plan's `loop.yaml`, as now.
- Keep the record format, so that the gates of the pilot child steps read it as before (`| full | 3 | 0 | 6/6 |`, `median-...`, `criterion-7: ...`, `fixture-fault-caught-at: ...`, `cross-fault-caught-at: ...`, `exclusive-overlaps: ...`).
- No tool writes outside the scratch directory and the record file. No tool needs a credential.

In `tests/test_pilot_tools.py`, add to the scratch target of the tests what made the real target fail:

- a test that reads `test-levels.toml` and requires `ci_workflow` (like a parity test);
- a generated index file with a `--check` mode in the context check, and a secret scan that rejects absolute home paths in tracked files.

Both arms and the probes must finish on that target. Test the baseline clone of the runner with a commit that does not exist (error), and a fixture file that matches no `escalate` rule (error). Keep the existing tests. Do not remove or weaken one.

## Do not change

The seed of the pilot child. The gate. The runner outside `plans/test-scheduling/pilot/`.

## Done when

The gate passes. Record the revision, the commands, the results and each skipped check in this file.

## Resume notes

(none)

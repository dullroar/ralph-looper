---
id: 02-ci-inventory
status: done
depends_on: []
touches:
  - .github/workflows/context.yml
  - scripts/run_runner_tests.py
  - scripts/AGENTS.md
  - tests/test_runner_inventory.py
lane: none
gate: python3 tests/test_runner_inventory.py && python3 scripts/build_indexes.py --check && python3 scripts/check_context.py
claimed_by: codex gpt-6.1-terra
claimed_at: "2026-12-12T17:02:22Z"
evidence: gate passed 2026-12-12 (driver-verified)
---

# Run each check once per CI candidate

Map the old context workflow commands to their single producer or retained
distinct evidence. Keep controls, check and runner-tests as stable job names.
Run the identical context and secret checks once under controls. Keep full
plan preflight and its independent purpose. Run PR and default-branch pushes
with full checks, retain unfiltered coverage and add manual dispatch. Feature
pushes had the same suite as PR updates. Preserve pinned actions and read-only
permissions. PR checkouts use the explicit full head SHA. The merge helper will
require that head to include the current default base.

Use the measured runner modules to size a small number of non-overlapping
parallel groups. Keep Bash and PowerShell shell suites and the existing
PowerShell requirement. Keep distinct timeout, recovery and scope checks.
Use a deterministic standard-library inventory for Python test files, with
new test files in the default group. A missing required file, an empty group,
a duplicate or a failed test must fail its gate. Keep direct file runs usable.
The stable runner-tests aggregate must run even when a group fails and pass
only on explicit success of all required runner groups. Give it dependencies
on the intended controls and preflight outcomes if that does not re-run them.
Test inventory equivalence, new file placement, missing/duplicate inventory,
and aggregate failure routing using the real workflow as appropriate. Record
the command-to-producer map and any retained intentional overlap in evidence.

## Evidence

- The hosted baseline is 492 seconds for the PR runner job. Its long-run,
  resume and target-preflight modules took 147, 143 and 71 seconds. The Bash
  and PowerShell shell suites took 24 and 46 seconds. These are baseline
  measurements, not results for this change.
- `controls` owns context, tracked-file secret and PR-range secret checks.
  `check` owns full plan preflight. `runner-mixed` owns both shell suites and
  the default Python group. `runner-python` runs long-run and resume groups.
  The default group owns all other Python test files, including target preflight, the manual
  report test and the previously unlisted plan-preflight tests. New files
  enter that group. Each Python file has one group.
- `runner-tests` requires explicit success from all four producers. The
  separate required `controls` and `check` jobs remain independent gates.
  Plan preflight and context checks retain their distinct purposes. Shell
  suites and Python driver tests retain distinct assertions and may exercise
  the same driver paths. The long-run job also runs the runbook review replay
  once with `RUNBOOK_DRIVER=pwsh`, for distinct PowerShell evidence.
- Run groups locally with `python3 scripts/run_runner_tests.py long-run`,
  `python3 scripts/run_runner_tests.py resume`,
  and `python3 scripts/run_runner_tests.py default`. Run shell suites with
  `bash tests/run.sh` and `command -v pwsh && bash tests/run-pwsh.sh`.
- Hosted timing and exact-head CI evidence remain for the final verification
  step. Local timing is not a hosted performance claim.
- The Bash shell suite and default Python group passed locally. Resume and
  target-preflight Python tests passed with PowerShell cases skipped. PowerShell is absent locally,
  so long-run failed and the PowerShell shell suite was not run. Verify on a
  host with PowerShell. The default run also found a direct
  `test_explain_batch.py` failure in an earlier group run: a read-only `/tmp/.git` directory makes
  scratch plans appear to belong to `/tmp`. The orchestrator reran the direct
  test with a fresh temporary directory under `/dev/shm`, outside that marker.
  All 15 unchanged tests passed. With a separately located PowerShell binary,
  the direct PowerShell review replay passed in 19.551 seconds. Hosted evidence
  remains required.

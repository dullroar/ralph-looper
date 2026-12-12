---
id: 02-ci-inventory
status: pending
depends_on: []
touches:
  - .github/workflows/context.yml
  - scripts/run_runner_tests.py
  - scripts/AGENTS.md
  - tests/test_runner_inventory.py
lane: none
gate: python3 tests/test_runner_inventory.py && python3 scripts/build_indexes.py --check && python3 scripts/check_context.py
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

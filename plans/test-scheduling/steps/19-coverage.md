---
id: 19-coverage
status: pending
depends_on: [18-fleet]
touches:
  - plans/test-scheduling/records/coverage.md
  - plans/test-scheduling/fleet/check_coverage.py
  - tests/test_fleet_coverage.py
lane: none
gate: python3 tests/test_fleet_coverage.py && python3 plans/test-scheduling/fleet/check_coverage.py && test -s plans/test-scheduling/records/coverage.md && python3 scripts/check_context.py
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Account for each repository of the owner inventory

## Change

Write `fleet/check_coverage.py`. It reads the refreshed owner inventory, the fan-out records and the publication receipts from the runtime directory. For each repository it requires one result: `adopted`, `declaration only`, `not applicable`, `deferred`, `exempt`, `excluded` or `outstanding`, with its evidence. For an adopted target it reads the fetched default branch: the declaration validates, and the parity test is there. It fails for a repository without a row, for two rows, for a missing receipt and for a stale inventory. It prints counts only.

Write `records/coverage.md`: the counts for each result, the denominator, the date of the inventory, and criterion 9 of the [plan](../plan.md#acceptance-criteria). Name a public repository only where the name is necessary: the template, the pilot and the two deferred repositories. For the deferred repositories, give the measured numbers of the [findings](../evidence.md) and the first steps for their later adoption.

Test the checker with synthetic inventories: complete, a missing row, a double row, an adopted target without a declaration, and an old inventory.

## Do not change

The denominator. A repository leaves it only by a recorded owner decision.

## Done when

The gate passes. Record the revision, the commands, the results and each skipped check in this file.

## Resume notes

(none)

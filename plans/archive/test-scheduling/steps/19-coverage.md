---
id: 19-coverage
status: done
depends_on: [18-fleet]
touches:
  - plans/archive/test-scheduling/records/coverage.md
  - plans/archive/test-scheduling/fleet/check_coverage.py
  - tests/test_fleet_coverage.py
lane: none
gate: python3 tests/test_fleet_coverage.py && python3 plans/archive/test-scheduling/fleet/check_coverage.py && test -s plans/archive/test-scheduling/records/coverage.md && python3 scripts/check_context.py
claimed_by: claude claude-sonnet-5-5
claimed_at: "2026-12-15T17:58:28Z"
evidence: gate passed 2026-12-15 (driver-verified)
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

## Operator inputs (2026-12-15)

In the runtime directory of this plan (`$RALPH_WORK/ralph-looper/test-scheduling`, outside Git):

- `operator/owner-inventory.tsv`: the refreshed owner inventory from GitHub (`repo`, `archived`, `visibility`, `refreshed_on`). 37 repositories. This is the denominator.
- `operator/owner-decisions.json`: deferred and exempt repositories.
- `operator/assignment.tsv`: the shape and reason of each fleet row (from `fleet/render.py`), with `deferred` for the target that had unmerged plan branches.
- `operator/receipts/<repo>.json`: one publication receipt for each published child (`pr`, `verified_head`, `accepted_tree`, `merge_commit`, `merged_tree`, `checks`, `published_on`): 26 fleet targets, the template and the pilot.
- `$RALPH_WORK/fanout/test-scheduling/<wave>/`: the fan-out records of each wave (`pilot`, `template`, `fleet-1` to `fleet-13`).
- `ralph-looper` itself adopts through this plan branch; it is published with the plan. Count it as `adopted` only when the declaration is on its default branch, otherwise `outstanding` with that reason.
- An archived repository is `excluded`. A repository that is both exempt and archived is `excluded`.

## Resume notes

- Commands run: `python3 tests/test_fleet_coverage.py` (13 tests, OK), `python3 plans/archive/test-scheduling/fleet/check_coverage.py` (`coverage: ok`, 37 of 37 rows), `python3 scripts/check_context.py` (all ok).
- Result on 2026-12-15: adopted 21, declaration only 7, not applicable 0, deferred 3, exempt 3, excluded 2, outstanding 1 (`ralph-looper`, until its declaration is on its default branch).
- Skipped check: the clones were read at their last fetch, with no call to GitHub. Remaining risk: a default branch that moved later. Next verification: fetch, then run the checker in step 20.

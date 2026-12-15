---
id: 02-suite-ids
status: done
depends_on: []
touches:
  - lib/suite_ids.py
  - tests/test_suite_ids.py
  - tests/fixtures/suite_ids
lane: none
gate: python3 tests/test_suite_ids.py && python3 scripts/check_context.py
claimed_by: claude claude-sonnet-5-5
claimed_at: "2026-12-14T23:02:00Z"
evidence: gate passed 2026-12-14 (driver-verified)
---

# Read test IDs from three report formats and compare them exactly

## Change

Write `lib/suite_ids.py` with the Python standard library only. It implements the section "Test-ID comparison" of the [design](../design.md).

- `collect unittest-verbose LOG`, `collect junit GLOB` and `collect lines FILE` write a sorted list of `status<TAB>id` lines. The statuses are `pass`, `fail`, `error` and `skip`. Print the counts and the SHA-256 of the list. Count an ID that occurs more than one time as a duplicate and keep each occurrence.
- `compare BEFORE AFTER [--retired FILE]` exits 1 for a missing ID, a new duplicate, or an ID that passed before and is skipped now. It prints each case with its ID. New IDs are printed and do not fail. `--retired` is a TSV file with the columns `id`, `owner_id` and `reason`. A missing ID is accepted only if its `owner_id` is in AFTER.
- Exit 2 for a report that it cannot read or that has no test. An empty report is never equal to another report.

Make the fixtures from real output: a verbose `unittest` run with a pass, a failure, an error, a skip with a reason and a subtest; a JUnit XML file from two different tools; a parameterized test; and a file in the `lines` format. Put them in `tests/fixtures/suite_ids/`. Do not write a personal path into a fixture.

Test each failure case with a clean control, so that a broken parser cannot count as a detected difference.

## Do not change

The drivers. The gate.

## Done when

The gate passes. Record the revision, the commands, the results and each skipped check in this file.

## Resume notes

(none)

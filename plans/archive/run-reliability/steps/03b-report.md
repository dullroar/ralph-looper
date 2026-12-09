---
id: 03b-report
status: done
depends_on: [03-attempt-results]
touches:
  - lib/report.py
  - tests/test_report.py
lane: none
gate: python3 tests/test_report.py
claimed_by: claude cli-default
claimed_at: "2026-12-09T02:06:46Z"
evidence: gate passed 2026-12-09 (driver-verified)
---

# Measure first-attempt merges and show missing evidence

## Change

Use the attempt identity and terminal disposition from step 03. Keep existing fields and their meaning. Expose denominators for observed first gate passes, first-attempt merges and unknown or incomplete outcomes. Report launches per merged step. Define zero-denominator output. Count a logical step once within a ledger and explain how fallback routes and resets affect attribution. Never attribute an ambiguous legacy outcome to a route.

Use mixed synthetic ledgers with repeated attempt number 1 after reset, interrupted launches, a fallback, an operator wait, two ledgers with the same step ID and a passing gate followed by scope rejection. Assert exact counts and denominators in JSON and in the human-readable formats. Verify compatibility for old ledgers and a new verified merge. Include one example where the gate rate is 100% and the first-attempt merge rate is zero.

## Done when

The gate passes. Record commands, observed results and revision.

## Evidence

Revision with the change: `378226c`.

| Command | Result |
| --- | --- |
| `python3 tests/test_report.py` | `PASS` |
| `python3 scripts/check_context.py` | All checks `ok` |

What the change reports (the `lib/report.py` docstring defines each field):

- First gate passes, first-attempt merges and unknown outcomes, each with its denominator. A rate with a zero denominator is `n/a` (JSON: null).
- Tracked launches per merged step, in the totals.
- One fixture has a gate rate of 100% and a first-attempt merge rate of zero (a scope rejection).

Changes to earlier behavior:

- An old gate line now belongs to the last run line before it. Before, the last gate line of a repeated attempt number applied to all of them.
- The step 03 regression now compares the earlier fields and the first table, not the full output. The new fields count start and outcome records.
- The `md` and `tsv` formats now print three tables. The first table is the same as before.

## Resume notes

(none)

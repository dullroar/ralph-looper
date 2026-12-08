---
id: 03b-report
status: pending
depends_on: [03-attempt-results]
touches:
  - lib/report.py
  - tests/test_report.py
lane: none
gate: python3 tests/test_report.py
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Measure first-attempt merges and show missing evidence

## Change

Use the attempt identity and terminal disposition from step 03. Keep existing fields and their meaning. Expose denominators for observed first gate passes, first-attempt merges and unknown or incomplete outcomes. Report launches per merged step. Define zero-denominator output. Count a logical step once within a ledger and explain how fallback routes and resets affect attribution. Never attribute an ambiguous legacy outcome to a route.

Use mixed synthetic ledgers with repeated attempt number 1 after reset, interrupted launches, a fallback, an operator wait, two ledgers with the same step ID and a passing gate followed by scope rejection. Assert exact counts and denominators in JSON and in the human-readable formats. Verify compatibility for old ledgers and a new verified merge. Include one example where the gate rate is 100% and the first-attempt merge rate is zero.

## Done when

The gate passes. Record commands, observed results and revision.

## Resume notes

(none)

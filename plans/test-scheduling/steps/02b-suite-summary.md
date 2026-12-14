---
id: 02b-suite-summary
status: pending
depends_on: [02-suite-ids]
touches:
  - lib/suite_ids.py
  - tests/test_suite_ids.py
  - tests/fixtures/suite_ids
  - docs/test-levels.md
lane: none
gate: python3 tests/test_suite_ids.py && python3 scripts/check_context.py
claimed_by: ""
claimed_at: ""
evidence: "Gate passed: python3 tests/test_suite_ids.py (32 tests OK) and python3 scripts/check_context.py (all ok). Real fixtures from python3 -m unittest -v with stderr merged: unittest-verbose-logs.txt (Ran 9, parser finds 7, exit 2), unittest-verbose-cut.txt (no summary, exit 2), unittest-verbose-clean.txt (control, exit 0). Each failure case has a control in tests. Skipped: bash tests/run.sh, not needed (drivers unchanged)."
---

# Check a verbose unittest inventory against the summary of the suite

## Why

The orchestrator added this step during the run. A spike in another repository found a fault in `collect unittest-verbose`. A Docker suite writes application logs to the same stream as `unittest -v`. Some log lines land between a test ID and its result. The parser then gives a partial inventory, or a wrong status, and `collect` still exits 0. Step 05 uses this inventory to decide a merge, so the inventory must be complete or the tool must fail.

## Change

In `lib/suite_ids.py`, `collect unittest-verbose` reads the summary that `unittest` prints at the end of the run:

- `Ran N test` or `Ran N tests`;
- then `OK` or `FAILED`, each with an optional part in parentheses such as `(failures=F, errors=E, skipped=S, expected failures=X, unexpected successes=U)`.

Then it compares the parsed rows with that summary:

- The number of tests that the parser found must be N. A test with subtests counts as one test, as `unittest` counts it. Define this exactly in the code and in the docs.
- Each count in the summary must equal the count of parsed rows with that status. A subtest failure counts as `unittest` counts it. Check this with a real fixture, not by assumption.
- A report without a summary line, or with more than one, is not complete.

If a check fails, `collect` exits 2 and prints one line that starts with `inventory does not match the suite summary:` and names the counts that differ. It writes no list file then. Keep each other behavior and exit code of `collect` and `compare`. The `junit` and `lines` formats do not change.

Fixtures, made from real output of `python3 -m unittest -v` with the Python standard library only, in `tests/fixtures/suite_ids/`:

- a run where log lines on stderr land between a test ID and its result (for example a test that writes to stderr with `logging`, with stdout and stderr merged), so that the parser loses or changes a result;
- a run without the summary (cut at the end);
- a clean control that passes.

Test each failure case with its clean control. A broken check must not count as a detected fault.

In `docs/test-levels.md`, add a short paragraph for targets: `ids = "unittest-verbose"` needs a report that only the test runner writes. If the suite writes logs to the same stream, write the `TextTestRunner` output to its own stream or file and print it after the suite finishes. Keep the same discovery and exit status. The outer command and the hosted gate do not change.

## Do not change

The drivers. The gate. The fixtures of step 02, except to add new files beside them.

## Done when

The gate passes. Record the revision, the commands, the results and each skipped check in this file.

## Resume notes

(none)

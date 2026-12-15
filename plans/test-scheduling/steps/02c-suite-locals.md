---
id: 02c-suite-locals
status: pending
depends_on: [02b-suite-summary]
touches:
  - lib/suite_ids.py
  - tests/test_suite_ids.py
  - tests/fixtures/suite_ids
  - docs/test-levels.md
lane: none
gate: python3 tests/test_suite_ids.py && python3 scripts/check_context.py
claimed_by: ""
claimed_at: ""
evidence: "Gate passed on Python 3.12.3: python3 tests/test_suite_ids.py (38 tests OK) and python3 scripts/check_context.py (all ok). Fixtures are real `python3 -m unittest -v` output. Skipped check: Python 3.11 was not run; the 3.11 and 3.12 suite.py handle fixture records the same way (addSkip or addError on an _ErrorHolder, no startTest). Remaining risk: a 3.11 print format difference. Next verification: run the fixtures with python3.11 where it exists."
---

# Read generated test IDs and class-level records exactly

## Why

The orchestrator added this step during the run. Another repository has 2,634 test outcomes and found two faults in `collect unittest-verbose`.

1. `_HEAD` and `_SUB` reject a path that contains `<locals>`. A test class made in a function prints as `test_x (pkg.make.<locals>.Gen.test_x) ... ok`. The parser drops it without a message. In that repository it dropped 80 outcomes.
2. `unittest` prints a skip or an error in a class or module fixture as a record of its own, for example `setUpClass (pkg.SkipSetup) ... skipped 'no backend'`. `unittest` counts it in `skipped` or `errors`, but not in `Ran N`. The parser counts it as a test.

The two faults can hide each other. The orchestrator reproduced this with the Python 3.12 standard library: one `<locals>` test, one plain test, one class skipped with a decorator, and one class that raises `SkipTest` in `setUpClass`. The output ends with `Ran 3 tests` and `OK (skipped=2)`. The parser loses the `<locals>` test and counts the `setUpClass` record as a test. Its counts equal the summary, so `collect` exits 0 with a wrong inventory.

## Change

In `lib/suite_ids.py`:

- Accept `<locals>` in the path of `_HEAD` and `_SUB`: replace `[\w.]+` with `(?:[\w.]|<locals>)+`. Keep `<locals>` in the ID as `unittest` prints it.
- Recognize the fixture records `setUpClass (pkg.Class)`, `tearDownClass (pkg.Class)`, `setUpModule (pkg)` and `tearDownModule (pkg)`, also in the `ERROR:` and `FAIL:` blocks if the parser reads them. Keep each one as a row with the ID `pkg.Class.setUpClass` (or the module form) and its status. Do not count it toward `Ran N`. Do count it toward the status counts of the summary, as `unittest` does. Read `unittest/suite.py` and `unittest/runner.py` of Python 3.11 and 3.12 to confirm what is counted, and write the rule in a comment.
- Keep every other behavior and exit code.

Fixtures in `tests/fixtures/suite_ids/`, made from real output of `python3 -m unittest -v` with the standard library only:

- the reproduction above, where the old parser exits 0 and is wrong;
- a `<locals>` test with subtests;
- an error in `setUpClass` and an error in `setUpModule`.

Tests: the reproduction gives 3 test rows plus 1 fixture row, with the `<locals>` ID present. Each case has a clean control. Run the step 02 and 02b tests unchanged.

In `docs/test-levels.md`, add one sentence: generated classes (`<locals>`) and fixture records are read; a fixture record is a row but not a test.

## Do not change

The drivers. The gate. The existing fixtures, except to add new files beside them.

## Done when

The gate passes. Record the revision, the commands, the results and each skipped check in this file.

## Resume notes

(none)

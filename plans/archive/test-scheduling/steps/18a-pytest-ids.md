---
id: 18a-pytest-ids
status: done
depends_on: [17-owner-go]
touches:
  - lib/suite_ids.py
  - lib/levels.py
  - lib/usage.py
  - plans/archive/test-scheduling/pilot/audit.py
  - tests/test_suite_ids.py
  - tests/test_levels.py
  - tests/test_pilot_tools.py
  - tests/fixtures/suite_ids
  - docs/test-levels.md
lane: none
gate: python3 tests/test_suite_ids.py && python3 tests/test_levels.py && python3 tests/test_pilot_tools.py && python3 scripts/check_context.py
claimed_by: claude claude-sonnet-5-5
claimed_at: "2026-12-15T16:15:09Z"
evidence: gate passed 2026-12-15 (driver-verified)
---

# Read the test IDs of a pytest suite

## Why

The orchestrator added this step during the fleet (step 18). Five fleet targets run their tests with pytest: in a Docker script (`pytest -m 'not integration'`, `pytest -q tests`) or on the host (`uv run pytest -q`). `lib/suite_ids.py` reads only `unittest-verbose`, JUnit XML files and plain lines, and the pilot audit tool (`plans/archive/test-scheduling/pilot/audit.py`) accepts only `--ids unittest-verbose`. The first pytest target blocked its audit: "the suite is pytest and prints no per-test IDs". A JUnit file written inside a container does not reach the host, so the report on standard output is the source.

## Change

- `lib/suite_ids.py`: add the format `pytest-verbose`. It reads the output of `pytest -v` (or `-vv`) from a log file, like `unittest-verbose`:
  - A result line is `<nodeid> <STATUS>` with an optional ` [ NN%]` at the end. STATUS is one of `PASSED`, `FAILED`, `ERROR`, `SKIPPED`, `XFAIL`, `XPASS`. The node ID is the test ID; keep parameters (`test_x[a-b]`) as they are.
  - Map the status like the other formats: pass, fail, error, skip. `XFAIL` is a skip; `XPASS` is a fail if the summary counts it as failed, otherwise a pass. State the rule in a comment.
  - Check the rows against the final summary line of pytest (`=+ 3 failed, 10 passed, 2 skipped, 1 xfailed in 1.23s =+`, any order, any subset). On a difference, fail with the same message prefix as `unittest-verbose`: `inventory does not match the suite summary:`. No summary line, or more than one, also fails.
  - A setup or teardown error of a test that also has a result is a second row of kind error, as pytest counts it (`ERROR at setup of ...`).
  - Lines that are not result lines (logs, captured output, warnings summary, short test summary info) are ignored. The short test summary section repeats IDs; do not count it twice.
- `lib/usage.py` `collect_ids`: pass the log file for `pytest-verbose`, as for `unittest-verbose`.
- `lib/levels.py`: accept `ids = "pytest-verbose"`. Update the error text.
- `plans/archive/test-scheduling/pilot/audit.py`: accept `--ids pytest-verbose`. Keep the record lines as they are; `report-split: yes` also for a pytest summary mismatch.
- `docs/test-levels.md`: name the new format and say that the suite command needs `-v` (pytest prints no IDs with `-q` or the default).
- Tests in `tests/test_suite_ids.py` with fixtures in `tests/fixtures/suite_ids/`: a clean `pytest -v` log (pass, fail, error, skip, xfail, parametrized IDs, a setup error), a log with lines of a logger between results, a log whose summary disagrees (exit 2 with the prefix), a log without a summary, and the `-q` output (exit 2: no rows). One test in `tests/test_levels.py` for the new value, one in `tests/test_pilot_tools.py` that runs the audit tool with `--ids pytest-verbose` on a fake suite command that prints a pytest log.

Take the fixture lines from a real pytest run if pytest is installed on the host (`python3 -m pytest --version`); otherwise write them by hand from the pytest documentation and say so.

## Do not change

The `unittest-verbose`, `junit` and `lines` parsers and their tests. The drivers. Any target repository.

## Done when

The gate passes. Record the revision, the commands, the results and each skipped check in "Resume notes".

## Resume notes

- Gate parts run on the worktree: `tests/test_suite_ids.py` (47 tests ok), `tests/test_levels.py` (60 ok), `tests/test_pilot_tools.py` (19 ok), `scripts/check_context.py` (all ok).
- Skipped check: pytest is not installed on the host, so the fixtures in `tests/fixtures/suite_ids/pytest-*.txt` are written by hand from the pytest documentation, not taken from a real run. Remaining risk: a real pytest version may print a line shape that the reader does not know. Next verification: run `pytest -v` of a fleet target and `suite_ids.py collect pytest-verbose` on its log.
- XPASS rule: a row is a pass; it is a fail only if the summary has no `xpassed` count (strict xfail).

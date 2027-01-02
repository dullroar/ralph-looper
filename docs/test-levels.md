# Test levels: the declaration

A target declares its test levels in one file: `test-levels.toml` at the root of the target. The tool `lib/levels.py` checks the file and decides which level a change owes. The design is in `plans/archive/test-scheduling/design.md`.

## Levels

| Level | Meaning | Declared in the file |
| --- | --- | --- |
| Focused | The `gate` of a step. It proves the change of that step. | No. The step file has it. |
| Regression | A broader command that finds a break between steps. | Optional. |
| Full | The canonical full suite. It uses the same commands as hosted CI. | Required. |

A target with a short suite declares only `full`.

## Format

The file is TOML. Python 3.11 or later reads it with `tomllib`. The host that wrote this page runs Python 3.12.3. This is the record for assumption A1: the tool needs 3.11 or later.

An unknown key or an unknown level is an error.

| Key | Type | Meaning |
| --- | --- | --- |
| `schema_version` | integer | Must be `1`. |
| `[levels.regression]`, `[levels.full]` | table | One table for each declared level. `full` is required. |
| `commands` | list of strings | Commands that run in order. The level passes only if each command exits 0. Needs at least one. |
| `timeout_minutes` | positive integer | Time limit for the level. |
| `exclusive` | true or false | `true`: only one exclusive check runs on the host at a time. Default `false`. |
| `ids` | string | Where the test IDs are: `unittest-verbose`, `pytest-verbose`, `junit:<glob>` or `lines:<file>`. |
| `ci_workflow` | string | The hosted workflow file that a parity test compares with this level. |
| `ci_only` | list of strings | Command prefixes that run only in hosted CI. |
| `[[escalate]]` | array of tables | Rules that ask for a higher level. See below. |
| `[[contract]]` | array of tables | Rules for paths that other repositories use. See below. |

An `escalate` rule has these keys:

| Key | Type | Meaning |
| --- | --- | --- |
| `reason` | string | Why the paths are sensitive. Required. |
| `paths` | list of strings | Path globs. Required. |
| `level` | `regression` or `full` | The level that a matching change owes. Required. |
| `compare_ids` | true or false | `true`: the test IDs before and after must be equal. Default `false`. |

`ids = "unittest-verbose"` needs a report that only the test runner writes. `suite_ids.py collect` checks the rows against the summary of the run (`Ran N tests`, then `OK` or `FAILED (...)`). A test with subtests is one test, as `unittest` counts it. Each subtest result counts in its own status. Generated classes (`<locals>`) and fixture records are read: a fixture record (`setUpClass`, `tearDownClass`, `setUpModule`, `tearDownModule`) is a row but not a test. If the counts differ, or the summary is missing or not unique, `collect` prints a line that starts with `inventory does not match the suite summary:` and exits 2. It writes no list. The cause is often that the suite writes logs to the same stream. Then write the `TextTestRunner` output to its own stream or file and print it after the suite finishes. Keep the same discovery and exit status. The outer command and the hosted gate do not change.

A level can run more than one verbose unittest command. The driver
records the byte offset after each process exits. It checks each report
against its own summary and combines all rows, including duplicate IDs.
Two summaries from one command still fail. Lines that look like shell
prompts do not split a report. The reader recognizes a Python asyncio
slow-task diagnostic between a test ID and its result only if the runner
prints the actual result. Any other interleaved text can make the report
unreadable. The raw log stays unchanged.

`ids = "pytest-verbose"` reads the result lines of `pytest -v` (`<nodeid> PASSED [ 50%]`). The suite command must run pytest with `-v`: pytest prints no test IDs with `-q` or with the default output, and `collect` then finds no test. `collect` checks the rows against the one final summary line of pytest (`3 failed, 10 passed, 1 xfailed in 1.2s`). The same mismatch message and exit code apply. `XFAIL` is a skip. A setup or teardown error is a row of its own, as pytest counts it. The `short test summary info` section is not read. If the suite runs in a container, read the report from standard output: a JUnit file in the container does not reach the host.

A `contract` rule has these keys. All four are required.

| Key | Type | Meaning |
| --- | --- | --- |
| `name` | string | The name of the contract. |
| `paths` | list of strings | Path globs that consumers depend on. |
| `check` | string | The command in the producer that holds the expectations of the consumers. |
| `consumers` | list of strings | The repositories that must also run a check. |

## Example

```toml
schema_version = 1

[levels.regression]
commands = ["python3 -m unittest discover -s tests"]
timeout_minutes = 10

[levels.full]
commands = [
  "python3 scripts/secret_guard.py --tracked",
  "python3 -m unittest discover -s tests -v",
  "python3 scripts/check_context.py",
]
timeout_minutes = 30
exclusive = true
ids = "unittest-verbose"
ci_workflow = ".github/workflows/context.yml"
ci_only = ["python3 scripts/secret_guard.py --range"]

[[escalate]]
reason = "shared fixtures and test discovery"
paths = ["tests/fixtures/**", "tests/conftest.py", "pyproject.toml"]
level = "full"
compare_ids = true

[[escalate]]
reason = "security controls and test infrastructure"
paths = ["scripts/secret_guard.py", "controls.toml", ".github/workflows/**"]
level = "full"

[[contract]]
name = "step-front-matter"
paths = ["lib/pick_step.py"]
check = "python3 tests/test_contracts.py"
consumers = ["repo-template"]
```

## Which level a step owes

A step owes more than its gate when one of these is true:

1. The step file has `test_level: regression` or `test_level: full`.
2. A changed path matches an `escalate` rule.
3. The step changes the declaration file. This always owes `full`.

The highest level wins. If two rules ask for the same level, the first rule in the file wins. Paths match with the glob rules of `lib/pick_step.py`. There is no second matcher.

The rules should cover four groups of sensitive paths: shared fixtures, test discovery, security controls and test infrastructure.

## Commands

All commands read the declaration from the file that you name.

```bash
python3 lib/levels.py validate test-levels.toml
python3 lib/levels.py owed test-levels.toml [--test-level LEVEL] PATH...
python3 lib/levels.py digest test-levels.toml
python3 lib/levels.py show test-levels.toml full
```

| Command | Output |
| --- | --- |
| `validate` | `levels: ok FILE`, or the list of errors. |
| `owed` | Three lines: `level=`, `rule=` and `compare_ids=`. With no declaration, it adds `flag=missing-declaration`. |
| `digest` | SHA-256 of the file, then SHA-256 of the command list of each declared level. |
| `show` | JSON with `commands`, `timeout_minutes`, `exclusive` and `ids`. The drivers read it. |

Exit codes: 0 for success, 1 for an invalid declaration, 2 for a file that cannot be read or wrong use.

`--test-level` is the `test_level` of the step file. A lower `test_level` than the rule does not lower the result.

## A target without the file

`owed` prints `level=focused` and `flag=missing-declaration` and exits 0. The driver then runs as it does today. It prints this notice:

```text
levels: NOTICE: no test-levels.toml at <commit>. The plan head is NOT ACCEPTED by the driver.
```

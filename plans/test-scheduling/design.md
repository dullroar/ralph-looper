# Design: test levels, evidence and escalation

This file is the contract for the steps of this plan. The reasons are in the [findings](evidence.md). A step can refine a detail and must record the decision in its Resume notes. A step must not drop an invariant.

## Terms

| Term | Meaning |
| --- | --- |
| Test level | How much a check covers. There are three: focused, regression and full. The word "tier" stays the name of the model tier. |
| Focused | The `gate` of a step. It proves the change of that step. |
| Regression | A broader command that the target declares. It finds a break between steps. |
| Full | The canonical full suite of the target: the same commands that its hosted CI requires. |
| Checkpoint | A check that the driver runs between batches on the plan head, in a detached worktree. No worker runs then. |
| Candidate | The exact content under test: a Git tree. |
| Evidence record | One JSON line for one check run. |
| Fresh | An evidence record that still proves its candidate. Else it is stale or missing. |
| Exclusive check | A check that must not run at the same time as another exclusive check on the host. |

## The schedule

| When | Level | Runs on | Who runs it | If it fails |
| --- | --- | --- | --- | --- |
| The worker changes code | The tests that the step names | Step worktree | Worker | The worker repairs the change. |
| The worker finishes | Focused (the gate), one time | Step worktree | Worker | The worker repairs the change. |
| After the worker | Focused (the gate) | Step worktree | Driver | The attempt fails, as today. |
| Before the merge, if the step owes more | Regression or full | Step worktree | Driver | The attempt fails. The worker continues in the same worktree with the log. |
| After each `regression_every` merged steps | Regression | Plan head, frozen | Driver | The driver names the first failing merge and stops with exit 13. No attempt is counted. |
| All steps are done | Full | Plan head, frozen | Driver | The driver stops with exit 13. The orchestrator adds a repair step. |
| Before release | Full, hosted | Pull request head | CI and the merge helper | The merge helper refuses. This exists today and does not change. |

A step owes more than its gate when one of these is true:

1. The step file has `test_level: regression` or `test_level: full`. The planner sets it.
2. A changed path of the step matches an `escalate` rule of the target declaration.
3. The step changes the declaration file itself.

The orchestrator can also run a level on the plan head at any time with `--check LEVEL`. This starts no worker and counts no attempt.

## The declaration: `test-levels.toml`

The file is at the root of the target. The target owns it. The driver reads the committed copy of the plan commit, as it does for the plan checker. It never reads the copy of a step worktree.

```toml
schema_version = 1

[levels.regression]
commands = ["python3 -m unittest discover -s tests"]
timeout_minutes = 10

[levels.full]
commands = [
  "python3 scripts/secret_guard.py --tracked",
  "python3 scripts/plan_preflight.py --all",
  "python3 -m unittest discover -s tests -v",
  "python3 scripts/check_context.py",
]
timeout_minutes = 30
exclusive = true
ids = "unittest-verbose"          # or "junit:<glob>" or "lines:<file>"
ci_workflow = ".github/workflows/context.yml"
ci_only = ["python3 scripts/secret_guard.py --range"]

[[escalate]]
reason = "shared fixtures and test discovery"
paths = ["tests/fixtures/**", "tests/conftest.py", "pyproject.toml"]
level = "full"
compare_ids = true

[[escalate]]
reason = "security controls and test infrastructure"
paths = ["scripts/secret_guard.py", "controls.toml", "scripts/controls-requirements.txt", ".github/workflows/**", "test-levels.toml"]
level = "full"

[[contract]]
name = "step-front-matter"
paths = ["lib/pick_step.py"]
check = "python3 tests/test_contracts.py"
consumers = ["repo-template", "deterministic-controls"]
```

Rules:

- `levels.full` is required when the file exists. `levels.regression` is optional. A target with a short suite declares only `full`.
- `commands` run in order, each with its own time record. The level passes only if each command exits 0.
- `ids` tells the driver where the test IDs are: the log of a verbose `unittest` run, JUnit XML files, or a file with one `status<TAB>id` line for each test. Without `ids`, the record says that the IDs are unknown, and a rule with `compare_ids` fails closed.
- `ci_workflow` and `ci_only` let a test in the target compare the full level with the hosted workflow. Each `run:` command of the required jobs must be in `commands` or start with a `ci_only` entry.
- A file that does not parse, an unknown key or an unknown level stops the run before a worker starts (exit 11), as a broken plan checker does.
- Without the file, the driver prints `levels: NOTICE: no test-levels.toml at <commit>. The plan head is NOT ACCEPTED by the driver.` and runs as it does today.

## Step and plan keys

- `test_level` in the step front matter: `regression` or `full`. Optional. The driver adds it to its protected keys (`lib/pick_step.py`) and to the contract keys (`lib/resume_step.py`). A worker that changes it fails the attempt. An amendment that changes it needs reconciliation.
- `regression_every` in `plans/<plan>/loop.yaml`: a count of merged steps. `0` (default) means that a regression checkpoint runs only when a rule asks for it.

## Evidence records

The driver appends one record for each check to `evidence.jsonl` in the work directory of the plan. The record has no log text, no prompt and no path outside the repository.

| Field | Content |
| --- | --- |
| `ts`, `plan`, `step` | Time, plan and step (`null` for a checkpoint). |
| `kind` | `gate`, `escalation`, `checkpoint`, `acceptance` or `manual` (`--check`). |
| `level` | `focused`, `regression` or `full`. |
| `commit`, `tree` | The commit under test and its tree. For a step worktree with uncommitted work, the tree of all tracked and untracked files that Git does not ignore, at the start of the check. |
| `exact` | `false` if tracked content changed while the check ran, or if the merged tree differs from the checked tree in more than the step file. |
| `command_digest`, `declaration_digest` | SHA-256 of the command text and of the declaration file. The step file at `spec_commit` has the gate text. |
| `commands` | For each command: exit code, duration in milliseconds, timeout flag. |
| `result` | `pass`, `fail`, `timeout` or `error`. |
| `ids` | Counts of passed, failed, skipped and duplicate test IDs, and the digest of the sorted ID list. `null` if unknown. The full list is a file beside the ledger. |
| `conditions` | Batch peers at the start, the 1-minute load average, `exclusive` (true or false), the wait for the exclusive lock, the host platform. |
| `attempt_id` | The identity of the attempt in the usage ledger, when there is one. |

The step file gets `evidence: gate passed <date> at tree <12 hex> (driver-verified)`. The usage ledger keeps its records and gets the gate duration.

### When evidence is stale

A record is fresh for a candidate only if all of these are true:

1. `tree` equals the tree of the candidate.
2. `level` equals the level that the candidate needs. A pass of one level does not stand in for another level.
3. `command_digest` and `declaration_digest` equal the current ones.
4. `result` is `pass`, `exact` is true, and no command has a timeout.
5. No required test of the record is skipped where the earlier fresh record ran it.
6. No contract check is owed for the candidate.

`ralph-looper --evidence` (read-only) prints the verdict for the plan head: `fresh`, `stale` or `missing`, with the first reason and the commits since the last fresh record. At "ALL STEPS DONE" the driver uses a fresh acceptance record and does not run the full level again. In all other cases it runs the level. A commit on the plan branch after acceptance makes the record stale. This includes the archive commit of a finished plan. Hosted CI on the pull request head then gives the release evidence.

## Test-ID comparison

`lib/suite_ids.py` reads the three `ids` sources and writes a sorted list of `status<TAB>id`. `compare BEFORE AFTER` fails for:

- an ID that is in BEFORE and not in AFTER;
- an ID that occurs more than one time in AFTER and did not in BEFORE;
- an ID that passed in BEFORE and is skipped in AFTER.

For `unittest-verbose`, `collect` also checks the parsed rows against the summary that `unittest` prints at the end (`Ran N tests`, then `OK` or `FAILED (...)`). A missing summary, a different test count or a different status count is a fault (exit 2): the report is not used as evidence. An ID can contain `<locals>` (a class made in a function). A class or module fixture record such as `setUpClass (pkg.Class) ... skipped` is a row with its status, but it is not a test: `unittest` counts it in the status counts and not in `Ran N`. A suite that writes logs to the same stream as the runner can split a test ID from its result. Such a target writes the `TextTestRunner` report to its own stream and prints it after the suite. The discovery, the exit status, the outer command and the hosted gate stay the same.

A reviewed file `plans/<plan>/retired-tests.tsv` (columns `id`, `owner_id`, `reason`) can explain a removed ID by the retained test that owns the assertion. The file is on the plan branch and no step of the plan may have it in `touches`, unless the owner approved that step. New IDs are reported and do not fail.

For a rule with `compare_ids = true`, the driver also records the duration of each command on the base tree and on the step tree. It uses a fresh record of the base tree when one exists.

## Cross-repository contracts

A `[[contract]]` rule names paths that other repositories depend on. When a step changes such a path:

1. The driver runs `check` before the merge. It is a test in the producer that holds the expectations of the consumers.
2. The driver writes an owed record for each consumer.
3. `python3 lib/contracts.py run` discharges the record. For each consumer under `$REPOS_ROOT`, it makes a scratch worktree of the default branch, sets `CONTRACT_PRODUCER` to the producer candidate, and runs the consumer check that the consumer declares for that contract name. It never pushes and never changes a checkout.
4. Acceptance fails while a contract check is owed. If `$REPOS_ROOT` is not set or a consumer is not there, the record stays owed and the driver says who must run the check.

## Concurrency and timed tests

- A level with `exclusive = true` runs under a lock for the host (`exclusive.lock` in the runtime root). Two drivers, also two children of one fan-out, cannot run exclusive checks at the same time.
- A checkpoint runs between batches. No worker and no other gate of that driver runs then.
- Each evidence record has the load and the number of batch peers. A timeout or a failure under load is then visible as such.
- Before dispatch, the driver fails (exit 11) when `jobs` is more than 1 and a step gate has a command of an exclusive level. The message tells the planner to move that command to a level.
- The lock does not stop the workers of other drivers. A fan-out wave must keep `--jobs` inside the measured capacity of the host. The planner guide says how to measure it.

## Stop rules for retries

The [retry findings](evidence.md#retries) show that the next attempt after some failures never merged. After each failed attempt the driver decides if another attempt can help. `lib/retry.py` holds the decision for both drivers.

| At the end of the failed attempt | Rule | Reason word | Measured |
| --- | --- | --- | --- |
| The worker said `blocked` | Stop | `worker-blocked` | 0 of 14 retries merged |
| The worker said `partial` and the worktree has no new content | Stop | `no-progress` | 0 of 4 retries merged |
| The worker reached the timeout and the worktree has no new content | Stop | `timeout-no-progress` | 2 of 3 retries reached the timeout again |
| The worktree is equal to the worktree of the last failed attempt | Stop | `unchanged-repeat` | The orchestrator guide says this today; a person must see it |
| A script step failed and the plan commit did not change | Stop | `script-unchanged` | 0 of 21 third attempts of a script merged |
| The worker finished and the gate failed | Retry, up to `max_attempts` | | 17 of 19 retries merged |
| The worker reached the timeout, with new content | Retry, up to `max_attempts` | | 1 of 1 retries merged |
| The worker said `partial`, with new content | Retry one time | | 0 of 4 retries merged. The rule stays, because a worker that has no budget left ends this way. Step 16 looks at the count again. |

"Stop" means: the driver commits `status: blocked` with the reason, writes the outcome with the disposition `escalated`, prints `NEEDS ORCHESTRATOR: <step>: <reason>`, and continues independent steps. The run ends with exit 11, as today for a blocked step. The orchestrator reads the Resume notes and the gate log, then amends, repairs or asks the owner, as the orchestrator guide says.

The driver reads the last `STEP-RESULT` line of the worker output. This line can stop a step. It can never pass one.

The planner guide gets one rule from the same data: set `step_timeout_minutes` from measured worker times, not from the longest time that someone can think of.

## Proposed file changes

| File | Repository | Kind | Change | Step |
| --- | --- | --- | --- | --- |
| `lib/levels.py`, `docs/test-levels.md` | ralph-looper | governs | New. Parse and validate the declaration. Decide the owed level from changed paths. | 01 |
| `lib/suite_ids.py` | ralph-looper | governs | New. Normalize and compare test IDs. | 02 |
| `lib/evidence.py` | ralph-looper | governs | New. Write evidence records. Give the freshness verdict. | 03 |
| `lib/retry.py` | ralph-looper | governs | New. Decide retry or stop after a failed attempt. Both drivers call it. | 03b |
| `ralph-looper`, `ralph-looper.ps1` | ralph-looper | governs | Record each gate. `--evidence`. The owed check before the merge. Checkpoints, acceptance, `--check`, exit 13. The exclusive lock. New capability words. | 04 to 07 |
| `lib/usage.py`, `lib/report.py` | ralph-looper | governs | The disposition `escalated` and its reason. Gate duration in the ledger. The stage `escalation`. Check counts by level in the report. | 03b, 04, 05 |
| `lib/pick_step.py`, `lib/resume_step.py` | ralph-looper | governs | `test_level` as a protected key and a contract key. | 05 |
| `lib/checkpoint.py` | ralph-looper | governs | New. When a checkpoint is due. The first failing merge. Acceptance. | 06 |
| `lib/contracts.py`, `lib/fanout.py` | ralph-looper | governs | New owed and discharge records. `fanout.py verify` requires fresh acceptance where the child declares levels. | 08 |
| `test-levels.toml` | ralph-looper | target-owned | New. The levels of this repository, from the existing runner groups. | 09 |
| `lib/PROMPT.md` | ralph-looper | governs all workers | Run the named tests while you work and the gate one time. Record revision, commands, results and skips. | 10 |
| `docs/planning.md`, `docs/orchestration.md`, `docs/routing.md`, `README.md`, `AGENTS.md`, `memory/test-ci-efficiency.md` | ralph-looper | guidance | The schedule, the decision table rows, the new exit code and capability words, the diagrams. | 10 |
| `test-levels.toml`, `tests/test_levels_parity.py` | repo-template | target-owned, inherited by new repositories | New. The levels of the template and the comparison with its workflow. | child |
| `plans/for-each-plan/plan.md`, `plans/for-each-plan/steps/00-step-template.md` | repo-template | copied when a plan starts | A "Test schedule" section. A comment line for `test_level`. | child |
| `AGENTS.md`, `docs/ralph-looper.md`, `memory/test-ci-efficiency.md` | repo-template | guidance, copied by hand | Three short rules and a link to the runner guide. No second copy of the guide. | child |
| `test-levels.toml`, a parity test | each downstream target | target-owned | New, from the audit of that target. | child |

No copied script changes. `scripts/plan_preflight.py` stays byte-identical in the fleet.

## Where guidance lives

| Reader | Place | Reason |
| --- | --- | --- |
| Worker | `lib/PROMPT.md` | One copy reaches each worker in each repository. |
| Planner | `docs/planning.md` | One copy. The worksheet gets the lines for the focused gate and the owed level. |
| Orchestrator | `docs/orchestration.md` | One copy. The decision table gets the new cases. |
| Anyone in a target | `test-levels.toml` of that target | The commands and the sensitive paths are facts of the target. The driver executes them. |
| Anyone in a target | `AGENTS.md` of the target | Three rules and a link. Long guidance does not go here, because copies differ. |

Rules that only a person can follow stay guidance. Rules that a script can decide go into the driver or the declaration.

## Protected invariants

1. The driver runs each gate itself. A worker's result is never evidence. A worker's word can stop its step and can never pass it.
2. The driver reads the gate, `touches`, the route keys, `test_level` and the declaration from the plan commit. A worker cannot change its own contract or the levels.
3. A change outside `touches` fails the attempt.
4. The secret guard runs before each merge. No new path merges work without it.
5. The plan checker of the target runs before dispatch.
6. No test, assertion or control is removed, skipped or weakened to save time. A retired assertion has a named retained owner.
7. The existing mutation and integrity tests stay and pass: the fixed mutations in `tests/test_review_cycle.py` and `tests/test_resume_amendment.py`, the runner inventory test, the tests of the secret guard and the tests of the merge helper.
8. A pass counts only for the tree, the command and the declaration that it names. A cached pass is never used for another candidate.
9. A skipped, timed-out, missing or stale result is not a pass. Each one is reported with its own word.
10. Bash and PowerShell drivers stay equal in behavior. One commit changes both.
11. An old plan, an old ledger and a target without the declaration work as today.
12. Agents get no credentials. Push, publication and fan-out `provision` and `run` stay with the operator.
13. The orchestrator does not change an acceptance criterion. A level, an `escalate` rule or a `retired-tests.tsv` entry changes only in a reviewed commit on the plan branch.
14. Hosted CI on the exact pull request head stays the release gate.

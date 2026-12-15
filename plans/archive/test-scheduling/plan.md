---
gist: "Read me when: you want plan runs to spend less time and fewer tokens on tests without losing coverage or acceptance authority."
---

# Plan: run the right tests at the right time

## Approach

Start with the [findings](evidence.md). The gate of a step runs at least two times for each attempt. Plans that put a broad suite in each gate spent 24% to 41% of their time in verification after the worker. Plans with focused gates spent 2% to 10%. The driver has one gate for each step and no way to ask for more when a step changes something that other tests depend on. A result does not name the revision that it proves.

The [design](design.md) adds three things and removes nothing.

**Test levels.** A step gate stays focused. A target declares a regression command and its canonical full suite in one file, `test-levels.toml`. The driver runs the regression level after a batch of merged steps, and the full level on the frozen plan head when all steps are done. Hosted CI on the pull request head stays the release gate.

**Escalation.** The declaration names the sensitive paths: shared fixtures, test discovery, security controls and test infrastructure. A step that changes one of them does not merge until the declared broader level passes on that step. A planner can ask for the same thing with `test_level` in the step file. An orchestrator can run a level on the plan head with `--check`.

**Evidence.** The driver records each check with its tree, command, result, time and conditions. A read-only command says if the evidence of a plan head is fresh, stale or missing. A change to discovery, sharding, fixtures or caching needs equal test IDs before and after, with duplicates and skips counted.

**Retries that can help.** The owner asked if the retry loop is worth its cost. The [record](evidence.md#retries) says: 92% of the steps merge at the first attempt. A retry after "the worker finished and the gate failed" merged 17 of 19 times. A retry after the worker said `blocked` or `partial` merged 0 of 18 times. Repeated worker timeouts took the most hours. So the loop stays, and the driver stops at once in the cases where a retry never helped. It tells the orchestrator in one line.

Put each rule where one copy reaches its reader. Worker rules go into the step prompt of the runner. Planner and orchestrator rules go into the two guides of the runner. Commands and sensitive paths are facts of a target and go into its declaration. Nothing new goes into a copied script.

The measured cost is mostly in two repositories that the owner deferred. Most other suites take less than two minutes. So the rollout is thin: a target with a short suite gets the declaration and the acceptance run, and no split of its gates. See the [rollout](rollout.md).

## Steps

| Step | Deliverable | Depends on |
| --- | --- | --- |
| [01-levels](steps/01-levels.md) | The declaration format, its validator and the owed-level decision | None |
| [02-suite-ids](steps/02-suite-ids.md) | Test IDs from three report formats, and an exact comparison | None |
| [02b-suite-summary](steps/02b-suite-summary.md) | A verbose unittest inventory must match the summary of the suite (added during the run) | 02 |
| [02c-suite-locals](steps/02c-suite-locals.md) | Generated test IDs (`<locals>`) and class-level records are read exactly (added during the run) | 02b |
| [03-evidence](steps/03-evidence.md) | Evidence records and the freshness verdict | None |
| [03b-early-stop](steps/03b-early-stop.md) | The driver stops a retry that cannot help and tells the orchestrator | 03 |
| [04-driver-evidence](steps/04-driver-evidence.md) | Both drivers record each gate and report evidence status | 03, 03b |
| [05-driver-escalation](steps/05-driver-escalation.md) | The owed level runs before the merge; `test_level` is a protected key | 01, 02, 02b, 04 |
| [06-driver-checkpoints](steps/06-driver-checkpoints.md) | Regression checkpoints, acceptance on the frozen plan head, `--check`, exit 13 | 05 |
| [07-exclusive](steps/07-exclusive.md) | Exclusive checks, load records and the refusal of a timed suite in a parallel gate | 06 |
| [08-contracts](steps/08-contracts.md) | Owed and discharged checks for cross-repository contracts; fan-out requires fresh acceptance | 07 |
| [09-own-levels](steps/09-own-levels.md) | The declaration of this repository and its comparison with the workflow | 01 |
| [10-guides](steps/10-guides.md) | Worker prompt, planner guide, orchestrator guide, routing reference, README diagrams | 08, 09, 02c |
| [11-replay](steps/11-replay.md) | Offline replay: old runner against new runner, both shells, with injected faults | 10 |
| [12-template-seed](steps/12-template-seed.md) | The child plan for `repo-template` | 11 |
| [13-template-run](steps/13-template-run.md) | Operator: run and publish the template child | 12 |
| [14-pilot-seed](steps/14-pilot-seed.md) | The child plan and the paired measurement for the pilot | 13 |
| [14b-pilot-tools-repair](steps/14b-pilot-tools-repair.md) | The pilot tools leave the target's declaration and tests intact; the full arm uses the old runner (added during the run) | 14 |
| [14c-pilot-exclusive-probe](steps/14c-pilot-exclusive-probe.md) | The exclusive probe reads the evidence records and leaves the declaration intact (added during the run) | 14b |
| [15-pilot-run](steps/15-pilot-run.md) | Operator: run and publish the pilot | 14, 14b, 14c |
| [16-pilot-lessons](steps/16-pilot-lessons.md) | Measured pilot results and the rule for each remaining target | 15 |
| [17-owner-go](steps/17-owner-go.md) | Operator: the owner decision about the fleet | 16 |
| [18a-pytest-ids](steps/18a-pytest-ids.md) | Read the test IDs of a pytest suite (added during the fleet) | 17 |
| [18-fleet](steps/18-fleet.md) | Operator: run and publish the remaining children in bounded waves | 17, 18a |
| [19-coverage](steps/19-coverage.md) | One recorded result for each repository of the owner inventory | 18 |
| [20-verify](steps/20-verify.md) | The acceptance table with measured values, and the full check of this repository | 19 |

## Parallelism

Steps 01, 02 and 03 own disjoint files and run together. Step 09 can run beside the driver steps. Steps 03b and 04 to 07 change both drivers in sequence. Step 08 changes the checkpoint helper and the fan-out tool after them. Use `jobs: 2`. Only one step at a time runs the shell suites.

## Test schedule of this plan

This plan uses the schedule that it builds.

| Level | Command | When |
| --- | --- | --- |
| Focused | The new test file of the step, and `python3 scripts/check_context.py` | The gate of each step |
| Escalated | `bash tests/run.sh` and `bash tests/run-pwsh.sh` | In the gate of each step that changes a driver (03b, 04 to 07) |
| Regression | `python3 scripts/run_runner_tests.py default` | Step 11, after the driver and guide steps merged |
| Full | The three runner groups, both shell suites, the PowerShell review replay, the plan preflight and the context check | Step 20, on the plan head |

A stable runner checkout drives this plan, so the old driver runs these gates. The table is therefore written into the gates by hand.

## Start and resume

Choose a host with Git, Bash, Python 3.11 or later, PowerShell 7 (`pwsh`) and the pinned controls. `pwsh` was not on the default path of the development host on 2026-12-14. The launcher of this run puts PowerShell 7.7.1 on the path, so it is there for workers and gates. The PowerShell test harness exits 0 without it, so the driver gates require it with `command -v pwsh`. Workers: the agent allowlist does not have the shell builtin `command`, and a compound command that contains it is refused as a whole. Check with `which pwsh` or `pwsh --version`. Do not report a step as blocked because `pwsh` is missing without that check.

```bash
command -v pwsh
python3 scripts/check_context.py
python3 scripts/plan_preflight.py plans/archive/test-scheduling
python3 -I lib/pick_step.py explain plans/archive/test-scheduling --max 2
./ralph-looper --repo . --plan test-scheduling --agent claude --jobs 2
```

Run the same driver command after an interruption. Steps 13, 15, 17 and 18 are operator steps. Start the parent again after each one.

## Acceptance criteria

Each criterion has a number that a command produces. Step 11 measures 1 to 6 and 10 with a fake agent and fixed inputs. The pilot measures 7 and 8. Step 19 measures 9.

| # | Criterion | Measure | Pass |
| --- | --- | --- | --- |
| 1 | Fewer runs of the full suite | The replay plan has 8 steps, `regression_every: 4` and one step that changes a shared fixture. Count the runs of the full command by a worker or the driver. | The old runner with the full command in each gate: 16. The new runner: 3 (the fixture step before and after its change, and acceptance), plus 2 regression runs. |
| 2 | No lost test | Compare the test IDs of the acceptance run with the IDs of a full run on the same tree by the old runner. | 0 missing, 0 new duplicates, 0 new skips. |
| 3 | Stale evidence is found | Change, one at a time: the tree, the command, the declaration, the level, the result (fail, timeout, skip), the `exact` flag, an owed contract check. Ask for the verdict. | 9 of 9 changes give `stale` or `missing`. The clean control gives `fresh`. (Corrected during the run: the list has 9 changes.) |
| 4 | Faults are caught at the planned point | Inject a step that breaks a shared fixture, and a step whose change passes its gate and breaks a test of an earlier step. | The first does not merge. The second is found at the next regression checkpoint, and the driver names its merge. |
| 5 | Controls stay | Run the existing suites and fixed mutations on the new runner. | All pass. No test is removed or skipped. The inventory test passes. |
| 6 | Old plans work | Run a plan without a declaration on the old and the new runner. | Equal batch and result lines, plus one notice line. `lib/report.py` reads a ledger with old and new records. |
| 7 | The pilot is faster and equal | Two runs of one fixture plan in scratch clones of the pilot: full command in each gate, and the new schedule. Three repeats each. | Full-suite runs fall by 50% or more. Median wall time is lower. The acceptance test IDs equal the baseline. Hosted CI passes on the exact head. |
| 8 | Timed tests keep a quiet host | Start two exclusive checks at the same time from two drivers. Record the lock waits and the durations alone and under load. | 0 overlaps. Both durations are reported. |
| 9 | The fleet is accounted for | Compare the coverage record with the owner inventory. | Each repository has one row with a result and its evidence. No row is empty. |
| 10 | No retry that cannot help | Count worker launches in the nine cases of step 03b on the old and the new runner. Apply the stop rules to the recorded ledgers with `tools/retry_stats.py`. | Fake agent: 14 launches in place of 25, with the same merges. (Corrected during the run: the old runner launches a failing script step 3 times before an orchestrator can amend it, so case 9 is 4, not 2.) Record of 2026-12-14: 17 attempts not started, 7.2 hours not spent, 0 merges by a worker lost. |

Tokens: the replay and the pilot fixture use no model, so they give no token number. Step 16 reports the tokens and the attempts for each merged step of the live pilot child, as an observation. A controlled token comparison is outside this plan.

## Risks and decisions

- **A late failure costs more to locate.** A regression checkpoint after four merges can fail for any of them. The driver finds the first failing merge by running the level on each merge in order. Keep `regression_every` small until the pilot gives a failure rate.
- **The driver stops when a checkpoint fails.** It does not let later steps build on a broken plan head. An unattended run then waits for an orchestrator. This is a deliberate choice. The alternative, to continue independent steps, hides the break.
- **A stop rule can stop a step that one more attempt would finish.** In the record this happened zero times. The rules keep the retry where the worker made progress. The pilot reports each escalated step that the orchestrator sent back unchanged.
- **A focused gate can be too narrow.** The gate still decides if a step is done. The planner guide keeps the rule that a gate must prove the change. The escalation rules and the checkpoint catch what a narrow gate misses, later.
- **Evidence is bound to the tree, not to the host.** Installed packages and Docker images are outside the tree. The record names the platform. A target that needs more must pin its environment in tracked files.
- **A declaration can drift from hosted CI.** The parity test in each target compares them. A target without hosted tests gets a visible row in the coverage record, and the owner decides.
- **A new exit code.** Exit 13 means "a checkpoint or acceptance failed". The fan-out tool treats each non-zero code as "not done", so old tools stay correct.
- **More driver code in two languages.** The decisions are in shared Python helpers. The two drivers only call them and run the commands.
- **A thin rollout can leave value unused.** The two deferred repositories have the long gates. Their rows stay open in the coverage record, with the measured numbers of this plan, for the time when their plans finish.

## Decisions that the owner must make

1. Before launch: approve this plan and the pilot target.
2. After the pilot (step 17): approve the fleet waves, the threshold between "declaration only" and "split the gates", and the handling of targets that have no hosted tests.
3. Later, outside this plan: when to adopt the levels in the two deferred repositories.

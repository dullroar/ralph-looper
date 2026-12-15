---
gist: "Read me when: you decide about the fleet of the test-scheduling plan, or you need the measured numbers of the pilot and the rule for each remaining target."
---

# Pilot lessons

The pilot target is `vips_mcp`. The numbers come from `records/pilot.tsv` (step 15), from the records of the child plan and from its usage ledger. The commands that read them are in "Sources and skipped checks".

## Criteria 7 and 8

| # | Part | Expected | Measured | Result |
| --- | --- | --- | --- | --- |
| 7 | Full-suite runs | Fall by 50% or more | 6 before, 3 after: 50.0% | Pass, with no margin |
| 7 | Median wall time | Lower | 410.13 s before, 215.91 s after: 47.4% less | Pass |
| 7 | Acceptance test IDs | Equal to the baseline | 59 IDs in each of three audit runs and in the full check; `ids_equal=yes` | Pass |
| 7 | Hosted CI on the exact head | Passes | The record names pull request 23 and the commit on the default branch. Step 15 publishes only after hosted CI passes. This step did not read the CI result itself. | Not verified here |
| 8 | Overlaps of exclusive checks | 0 | 0 | Pass |
| 8 | Durations reported | Alone and under load | Alone 71.31 s. Under load: first check 125.69 s, second check 62.23 s. | Pass |

Notes on the numbers:

- The fixture plan has 6 steps and `regression_every: 3`. The old runner ran the full command 6 times. The new runner ran it 3 times (1 acceptance, 2 escalation) and the regression level 2 times. The reduction is exact, so a plan with fewer escalations gives a larger one, and a plan with more escalations gives a smaller one.
- The Docker suite is 68.6 s of the 69.1 s of one full check. The regression level takes about 0.4 s. The three repeats of each arm differ by less than 1.1%.
- The first exclusive check waited 62.255 s for the lock. The second did not wait. The 125.69 s of the first check holds that wait.
- One target, one fixture plan and a fake agent gave these numbers. They show that the mechanism works. They do not give a fleet-wide gain.

## Tokens and attempts of the live pilot child

This is an observation without a control. The child ran once, with one agent route and no run of the old schedule on the same work. Do not read it as a saving or a cost of the new schedule.

Source: `python3 lib/report.py --ledger <child ledger> --format md`, and the ledger lines.

| Step | Launches | Seconds | Fresh in | Cache read | Cache write | Out | USD |
| --- | --- | --- | --- | --- | --- | --- | --- |
| p01-audit | 1 | 264 | 38,608 | 870,664 | 38,568 | 6,059 | 0.30 |
| p02-declare | 1 | 605 | 71,676 | 2,416,764 | 71,602 | 19,939 | 0.73 |
| p03-measure | 3 | 3,724 | 84,725 | 2,428,100 | 84,637 | 13,957 | 1.13 |
| p04-probe | 4 | 1,602 | 201,839 | 3,987,705 | 201,685 | 30,774 | 1.51 |
| p05-verify | 1 | 109 | 36,423 | 659,083 | 36,393 | 5,029 | 0.26 |
| Total | 10 | 6,304 | 433,271 | 10,362,316 | 432,885 | 75,758 | 3.94 |

- 5 steps merged in 10 launches (2.0 launches for each merged step). 3 of the 5 merged at the first launch.
- The seconds are worker seconds. The longest launch was 3,189 s (`p03-measure`, attempt 3 of the child).
- One model: `claude-sonnet-5-5`. No model mismatch.

## Escalated steps and retries

- 5 escalations, all with reason `worker-blocked`: 2 for `p03-measure` and 3 for `p04-probe`.
- Cause of each block: a defect of a pilot tool or of the step text, not of the target code and not of the new runner. The step files and the parent steps name three causes: the fixture plan that the tool wrote did not match the index and had an absolute path (operator fix `7ccc282`); the tools removed or rewrote `test-levels.toml`, so the parity test failed in each clone (parent step 14b); the exclusive probe added commands to `levels.full.commands` and the step gave a cross fault that no regression command reads (parent step 14c and amendment 3).
- Sent back unchanged: 0 that the files prove. Each retry came after an operator repair or an amendment. The amendment text for `p04-probe` attempts 1 and 2 was replaced in the step file, so those two are not provable from the files.
- Retries after a block: 5. 2 merged (the last launch of each step) and 3 were blocked again, each by a new cause.
- Retries after `partial` with progress: 0. The pilot had no `partial` result. The data does not support a decision to keep or to drop this retry. See the recommendation.
- Retries after "the worker finished and the gate failed": 0. The gates of the merged steps passed at the first check of the driver.

## Surprises

1. **The report was split by logs.** The runner could not read the test IDs of the first audit: it parsed 41 IDs and the summary said 51 (`report-split: yes`). The fix is in `scripts/test_docker.sh` (the report goes to its own stream and prints after the suite). After it, 59 IDs in each of three runs. The seed `docker-suite` has this rule.
2. **The audit read the committed state.** The first audit ran before the index entry of the plan was committed, and the container check `build_indexes.py` failed. All seeds now say: run `build_indexes.py` and commit first.
3. **The runner does not skip a `ci_only` command.** The first full check failed because `secret_guard.py --range` was in `commands`. This is a rule that matched too much. The seeds say that a CI-only command goes in `ci_only` only. A warning of the validator for a `ci_only` prefix in `commands` would remove the cause. This is an option for a later step. It is not needed for the fleet.
4. **The pilot tools broke the target.** They left the index of the fixture plan stale, wrote an absolute path, and removed or rewrote the declaration. The parity test of the target rejected each clone. Parent steps 14b and 14c repaired the tools. No runner defect.
5. **The audit found no command that it could not run, but two it must not run.** The two `ci_only` commands (`secret_guard.py --range` with the base and head variables) cannot run on the host. Hosted CI runs all 6 files of `tests/`: the gap is 0 tests.
6. **The lock added time only to the first check.** 62.255 s of wait, 0 s for the second, and 0.0 s in the check of step `p05-verify`. The wait is the length of the other check, not an overhead of the lock.
7. **The step text lacked a fix for the shared-fixture fault.** The worker wrote its own fault command (`broken` into the fixture file) and the exact command of the earlier attempt was lost. The final command is in the `probe.md` record of the child. The seeds of the fleet have no probe step, so they do not need it.
8. **The agent allowlist refused `cp` and variable expansion.** Workers wrote records with the Write tool and used literal paths. The seeds have this note.

## Recommendation

1. **Start the fleet: yes.** Criterion 7 is met on every part that this step could read (50.0% fewer full runs, 47.4% less wall time, equal IDs), and criterion 8 is met (0 overlaps). Two limits stay: the full-run reduction has no margin, and hosted CI on the exact head was not read here. Step 17 must check the CI result of pull request 23 before the owner approves. Use waves of 3 targets (`render.py --wave-size 3`), and start with the shapes whose audit is least likely to fail: `short-suite`, `content-book` and `no-exec`.
2. **Threshold between "short suite" and "long suite": 60 seconds, in place of the start value of 120.** The number: a split saves about `T` seconds for each full run that it avoids. The pilot avoided 3 of 6 runs with `T` = 62.2 s and saved 194.2 s. The cost of a checkpoint is small: the driver adds about 0.5 s to a full check (69.1 s total, 68.6 s Docker) and the regression level takes 0.4 s. The child costs about 1.75 h of worker time and 3.94 USD (5 steps). Below 60 s the same plan saves under 3 minutes, and that does not repay a child with 2 steps and an `escalate` list. At or above 60 s, the `long-suite` seed applies. `render.py` uses 60 s and the owner can set `--threshold`. One pilot is one data point: ask for a second measurement from the first `long-suite` child before the next wave.
3. **A target that has no hosted tests: declare `full` from the documented test command, record the number of tests that hosted CI does not run, and add no CI job.** The number: the pilot had 0 of 59 tests outside hosted CI, so the pilot does not set a limit. The seed `no-hosted` records `gap-tests: <n>` in the audit and in the declare record, and the coverage record of step 19 shows the number. The owner decides about a CI job for each target with a number above 0, with the number in hand.
4. **Retry after `partial` with progress: keep the rule as it is.** The pilot has 0 such cases, so it gives no number to drop it. The earlier record of the plan (see `evidence.md`) is the only source, and the stop rules did not stop a retry that would have helped.

## Applied to the seeds

The directory `seeds/fleet/` has one seed for each shape with a child: `long-suite`, `short-suite`, `docker-suite`, `content-book`, `no-exec` and `no-hosted`. The shapes `deferred`, `exempt` and `excluded` have no seed. Findings 1 to 3 and 8 are in the facts of the seeds. Finding 4 is in the runner repairs 14b and 14c, so the fleet needs no repair step. No finding of this record changes the driver, so no repair step is needed before the fleet.

`fleet/render.py` assigns each target in this order: archived (`excluded`), deferred by the owner, exempt, a running plan (`deferred`), no suite (`no-exec`), content (`content-book`), tests outside hosted CI (`no-hosted`), Docker (`docker-suite`), then the suite time against the threshold (`long-suite` or `short-suite`). Run `python3 -I plans/archive/test-scheduling/fleet/render.py --self-test` to check the rules. The operator writes `operator/inventory.tsv` and `audit/<repo>.facts` in the runtime directory. The tool writes `operator/assignment.tsv` and the wave manifests in `operator/waves/`. All of them stay outside Git.

## Sources and skipped checks

Commands run in this step:

- `python3 lib/report.py --ledger <child ledger> --format md`: 10 launches, 5 merged steps, 3.9393 USD, 6,304 s.
- `python3 plans/archive/test-scheduling/fleet/render.py --self-test`: 9 shapes.
- The gate of this step.

Skipped or not proven:

- Hosted CI on the exact head of `vips_mcp`: not read. Next verification: read the `check` and `controls` jobs of pull request 23 in step 17.
- Amendment text of `p04-probe` attempts 1 and 2: replaced in the step file. Remaining risk: the count of retries sent back unchanged can be above 0. Next verification: the orchestrator notes from the run.
- `render.py` ran on synthetic rows only. It has not read a real inventory. Next verification: the operator writes `operator/inventory.tsv` and the audit facts, then runs `render.py` and reads `assignment.tsv` before step 18.
- The seeds ran through no child run and no `plan_preflight.py` of a target. Next verification: `python3 lib/fanout.py ready --plan-dir plans/archive/test-scheduling --wave <wave>` for each wave.

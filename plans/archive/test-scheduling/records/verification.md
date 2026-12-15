---
gist: "Read me when: you need the acceptance table of the plan test-scheduling with measured values, the criteria that did not pass, the values that nobody measured, or the open gaps."
---

# Verification of the plan test-scheduling

Date of the step: 2026-12-15. Revision of the plan head at the start of the step: `145de34`. Host: the development laptop (WSL2), Python 3.12, PowerShell 7.7.1. The old stable runner checkout drove this plan.

## Acceptance table

| # | Criterion | Measured value | Command | Revision | Record file | Result |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Fewer runs of the full suite | Old runner 16 runs. New runner 3 full and 2 regression. Equal in bash and PowerShell. | `REPLAY_OUT=<file> REPLAY_SUITES=1 python3 tests/test_schedule_replay.py` (and with `RUNBOOK_DRIVER=pwsh`) | old `2791d4af5668`, new `7f4cb52d7535` | `records/replay.md` | Pass |
| 2 | No lost test | 9 IDs: 0 missing, 0 new duplicates, 0 new skips | same | same | `records/replay.md` | Pass |
| 3 | Stale evidence is found | 9 of 9 changes gave `stale`. Control gave `fresh`. | same | same | `records/replay.md` | Pass |
| 4 | Faults are caught at the planned point | Fixture fault: exit 11, not merged. Late fault: exit 13, merge named. | same | same | `records/replay.md` | Pass |
| 5 | Controls stay | `long-run`, `resume`, `default`, `bash tests/run.sh`, `bash tests/run-pwsh.sh` and the PowerShell review replay all exit 0. See "Full check of this step". | the gate of this step | see below | this file | Pass (see below) |
| 6 | Old plans work | Output equal plus one notice line. `lib/report.py` reads old and new records. | same as 1 | same | `records/replay.md` | Pass |
| 7 | The pilot is faster and equal | Full runs 6 to 3 (50.0%). Median wall time 410.13 s to 215.91 s (47.4% less). 59 IDs equal. | `records/pilot.tsv` readers of step 15 | pilot head of PR 23 of `vips_mcp` | `records/pilot-lessons.md`, `records/pilot.tsv` | Pass, with no margin on the 50% part. Hosted CI on the exact head was not read here. |
| 8 | Timed tests keep a quiet host | 0 overlaps. Alone 71.31 s. Under load 125.69 s and 62.23 s. | pilot probe | pilot | `records/pilot-lessons.md` | Pass |
| 9 | The fleet is accounted for | 37 rows for 37 repositories. Each has a result. | `python3 plans/archive/test-scheduling/fleet/check_coverage.py` | step 19 | `records/coverage.md` | Pass. In step 20 one row (this repository) was `outstanding`; after the plan was published (pull request 31) the checker counts it as `adopted`. |
| 10 | No retry that cannot help | Fake agent: 14 launches in place of 25, same merges. | same as 1 | same | `records/replay.md` | Pass |

## Criteria that did not fully pass

- 7: hosted CI on the exact head of the pilot was not read by any step. The reduction of full runs has no margin (50.0% for a 50% limit).
- 9: one row (`ralph-looper`) is `outstanding`. The checker was not run again in this step, because the sandbox of this step has no rights to fetch the clones. See "Values that nobody measured". Closed on 2026-12-15: the operator ran the checker after the plan was published; the row is `adopted` and the result is `coverage: ok`.

## Values that nobody measured

- Hosted time of each job of the context workflow, for the head of this plan and for the commit before this plan (`2791d4a`). Reason: the `gh` command is not allowed to this worker and an agent never pushes, so the head has no hosted run. Remaining risk: the job `runner-mixed` can be more than 60 seconds slower, and nobody knows. Next verification: after the pull request is open, read the job times of the workflow run for the head and for `2791d4a` (`gh run view <id> --json jobs`). If `runner-mixed` is more than 60 seconds slower, write a follow-up that assigns the new test files to runner groups from the measured times. Do not change the groups in the plan.
- Real ledger numbers for criterion 10 (17 attempts, 7.2 hours, 0 merges lost). They come from private ledgers of the host. The tool is tested, the value is not re-measured.
- Fetch state of the coverage checker (step 19 skipped check): clones were not fetched again. Next verification: fetch the clones and run `check_coverage.py` before the publication.
- Wall time of the new runner on a long suite: the replay target has 9 tests, so it shows no gain. The pilot (one target) is the only long-suite data.

## Open gaps of the findings

1. **G2 (tokens), first.** No before and after token measure exists for the same work. The replay and the pilot fixture use a fake agent. The live pilot child used 433,271 fresh input tokens, 75,758 output tokens and 3.94 USD for 5 steps in 10 launches. This is an observation without a control. The plan does not claim a token saving. Next verification: the first live plan after adoption, with `lib/report.py`.
2. **G1.** Worker gate runs are still not separate from other work. Only the driver side is recorded.
3. **G3.** Gate texts of the two deferred repositories were read on their default branches only.
4. **G4.** Hosted CI time of the new runner tests: not measured here (see above). Still open.
5. **G5.** Worker logs pair with attempts by order. Codex runs did not record tokens in the largest plan.
6. **G6.** The cause of ten attempts with a worker time below 5 seconds is not recorded.

## Full check of this step

Run on `145de34` with the gate of the step, one command at a time. The old driver runs the gate again.

| Command | Result |
| --- | --- |
| `python3 scripts/run_runner_tests.py long-run` | exit 0 (15, 13 and 6 tests) |
| `python3 scripts/run_runner_tests.py resume` | exit 0 (17, 54, 14 and 21 tests) |
| `python3 scripts/run_runner_tests.py default` | exit 0 (one skipped test in `test_schedule_replay.py`: the opt-in suite part, set by `REPLAY_SUITES`) |
| `bash tests/run.sh` | PASS |
| `which pwsh` | `pwsh` found, 7.7.1 |
| `bash tests/run-pwsh.sh` | PASS (PowerShell) |
| `RUNBOOK_DRIVER=pwsh python3 tests/test_runbook.py Runbook.test_review_repair_replay` | 1 test, OK |
| `python3 scripts/plan_preflight.py --all` | 0 errors, 0 notes |
| `python3 scripts/check_context.py` | all checks ok |

Each command passed. The skipped test is not a skipped check of the gate: the replay with suites is recorded in `records/replay.md`.

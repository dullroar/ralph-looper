# Findings, assumptions and gaps

This record keeps three things apart: what was observed, what the plan assumes, and what nobody measured yet. All observations are from 2026-12-14, on one development host, from committed files and from the runtime records of earlier plan runs.

To repeat the ledger numbers, run `python3 -I plans/archive/test-scheduling/tools/ledger_stats.py` and, for the retries, `python3 -I plans/archive/test-scheduling/tools/retry_stats.py`. Both tools read the records under `$RALPH_WORK` and write nothing.

## Findings

### F1. The gate of a step runs at least two times for each attempt

The worker prompt (`lib/PROMPT.md`, item 6) tells the worker to run the gate. The driver then runs the same gate again (`verify_step` in `ralph-looper`). The second run is the authoritative one. A plan author who puts the full suite in each gate pays for the full suite two or more times for each attempt of each step.

### F2. Verification after the worker took 31% of the measured time

The ledgers have 743 launched attempts with an outcome record, in 56 plan runs since 2026-12-09.

| Measure | Value |
| --- | --- |
| Worker time (the worker's own gate runs are inside it) | 3877 minutes |
| Driver verification time (gate, scope check, secret guard, merge) | 1744 minutes |
| Driver verification as a part of both | 31% |
| Attempts that ended at the driver gate | 89 |
| Driver gates that reached the timeout | 0 |

### F3. Broad gates cost much more than focused gates

| Plan run | Gate style | Attempts | Verification time | Part of the time | Median for one attempt |
| --- | --- | --- | --- | --- | --- |
| `reg-driven-los-poc` / `demo-correctness` | Repository-wide check chained with other checkers | 98 for 65 steps | 1042 minutes | 41% | 619 seconds |
| `compliance_poc` / `regaudit` | Broad offline suite | 29 for 20 steps | 198 minutes | 35% | 75 seconds |
| `compliance_poc` / `reg-driven-regimes` | Mixed | 83 for 73 steps | 456 minutes | 24% | 16 seconds |
| `compliance_poc` / 19 `regaudit-*` child plans | One checker and one test module for each step | 10 to 31 each | 0.5 to 4.2 minutes each | 2% to 10% | 1 to 6 seconds |

In `demo-correctness`, 33 attempts failed at the driver gate and 28 of 65 steps needed more than one attempt. The failed gates alone took 289 minutes. The 19 child plans prove that focused gates work in practice: the same driver and the same repository, with 2% to 10% of the time in verification.

### F4. Most of the measured cost is in the two deferred repositories

| Suite | Command | Result on this host, one run |
| --- | --- | --- |
| `dream` | `python3 -m unittest discover -s tests -p "test_dream_*.py"` | 596 tests in 19.6 seconds |
| `passphrase-deck`, Python part | `python3 -m unittest discover -s tests -p 'test_*.py'` | 72 tests in 12.8 seconds (browser tests not run) |
| `vips_mcp` | `bash scripts/test_docker.sh` (image build and container run, warm Docker cache) | 51 tests in 63 seconds, 77 seconds wall time |
| `ralph-looper`, hosted runner job before 2026-12-12 | The context workflow | 492 seconds (recorded in the archived plan `test-ci-efficiency`) |

For most in-scope targets the full suite takes less than two minutes. The saving for one step there is small. The large saving waits in the two deferred repositories. This plan builds and proves the mechanism where it is safe to do so. It keeps the fleet rollout thin where the suite is short.

### F5. A check result does not name what was checked

- The step file gets `evidence: gate passed <date> (driver-verified)`. It has a date. It has no commit, tree or command.
- The ledger records pass or fail, the exit code, the timeout flag and the elapsed time of the whole attempt. It has no gate duration, no command, no revision of the checked content and no test IDs. `merged_head` exists only after a merge.
- A new gate run replaces `logs/gate-<step>.out`.
- No command reports if a result is still valid for the current plan head.

### F6. With more than one job, no gate runs on the merged tree

The driver runs the gate in the step worktree. That worktree starts from the plan commit of the batch start. When two steps of one batch merge, the plan head is a tree that no gate checked. Only a later step, or a final step that the planner wrote, checks it. The guide tells the planner to "keep the full integration check in a final step". No checker enforces that.

### F7. The driver has no test level and no escalation

A step has one `gate`. A plan has one `gate_timeout_minutes`. The driver knows the changed paths of a step (the scope check lists them), but it does not use them to decide which tests are necessary. The hook rule and the contract rule of `repo-template` ask the planner to think about shared fixtures. They are guidance. Nothing executes them.

### F8. Gates run in parallel with workers and with each other

The orchestrator guide says so. `lane` serializes dispatch for a declared shared resource. Nothing gives a timed test a quiet host. In a fan-out, `--jobs` child drivers run at the same time and each can run several workers. The recorded runs have no gate timeout, but the largest runs used `jobs: 1`. A time-sensitive failure under load shows in the ledger as a normal gate failure, so the records cannot show how many there were.

### F9. Test guidance is in four places and the copies differ

| Place | Reach |
| --- | --- |
| `lib/PROMPT.md` in `ralph-looper` | One copy. Each worker in each repository reads it. |
| `docs/planning.md` and `docs/orchestration.md` in `ralph-looper` | One copy. Planners and orchestrators read it. |
| "Test setup and ownership" in the `AGENTS.md` of `repo-template` | Copied by hand. 5 of 39 local checkouts have it, the template included. |
| `memory/test-ci-efficiency.md` | 4 repositories, each with its own text. |

### F10. Copied files make each change a fleet rollout

`scripts/plan_preflight.py` is byte-identical in 33 checkouts. A change to it needs a new pin and a child plan in each repository. A check that lives in the runner needs one change.

### F11. Which files govern behavior

| Kind | Files |
| --- | --- |
| Govern the run (one copy, in `ralph-looper`) | `ralph-looper`, `ralph-looper.ps1`, `lib/pick_step.py`, `lib/resume_step.py`, `lib/target_preflight.py`, `lib/usage.py`, `lib/fanout.py`, `lib/PROMPT.md` |
| Govern a plan (in the target, on the plan branch) | `plans/<plan>/steps/*.md` front matter, `plans/<plan>/loop.yaml` |
| Copied from `repo-template` and pinned | `scripts/plan_preflight.py`, `scripts/check_context.py`, `scripts/secret_guard.py`, `scripts/controls-requirements.txt`, the `prit` scripts, `plans/for-each-plan/` |
| Generated | `memory/AGENTS.md`, `plans/AGENTS.md`, `scripts/AGENTS.md` (by `scripts/build_indexes.py`) |
| Owned by the target | Its tests, its CI workflows, its `AGENTS.md` text below the template sections |

### F12. How to find the downstream adopters

A repository uses the plan structure when it has `plans/` with step files that the picker can read. In the local survey, 38 of 39 checkouts have a `plans/` folder. The reliable denominator is the authenticated list of the owner's repositories, compared with the local checkouts. The archived plan `run-reliability` did this (33 of 35 repositories; 2 archived repositories excluded by the owner). A local directory listing is not sufficient: it has staging clones, a private archive copy and folders that are not repositories.

### F13. New front-matter keys do not break the plan checks

`plans.schema` in `deterministic-controls` and `scripts/plan_preflight.py` require six keys and ignore others. The driver compares only its own keys (`gate`, `touches`, `agent`, `fallback`, `run`). So an optional key is safe for old checkers, and a worker can change it unless the driver adds it to its protected keys.

### F14. The name `tier` is taken

`tier: light` in a step and `<agent>_model_<tier>` in `loop.yaml` select the model. This plan uses the word **level** for tests.

### F15. Some repositories do not run their tests in hosted CI

A text search of the workflow files found no test command in 8 in-scope repositories. Two of them have 14 and 21 test files. For those, a local full run is the only full evidence. The search can miss a test command behind a wrapper script.

### F16. The canonical full suite has no single definition

In `repo-template` the full local gate is a list of commands in `AGENTS.md`. The workflow has its own list. Nothing compares them.

### F17. The release gate exists

`scripts/prit-04-merge.sh` requires a successful run of the trusted workflow and its named jobs for the exact pull request head, with the current base as an ancestor. This plan does not change it.

### F18. PowerShell is not on the path of the development host

`command -v pwsh` found nothing on 2026-12-14. The gates of the driver steps require it.

## Retries

The owner asked on 2026-12-14: how often does a step fail until `max_attempts`, how much of that is a transient error, and is the retry loop worth its cost? The sample is the agent steps of the plan runs that have outcome records: 530 episodes, 90.6 hours. An episode is the attempts of one step until a merge.

### F19. 92% of the steps merge at the first attempt, and failed attempts take 31% of the time

486 of 530 episodes merged at the first attempt. The 67 failed attempts took 28.2 of 90.6 hours.

| Attempt | Started | Merged | Hours |
| --- | --- | --- | --- |
| 1 | 530 | 486 (92%) | 74.6 |
| 2 | 40 | 24 (60%) | 12.0 |
| 3 | 10 | 3 | 3.8 |
| 4 | 1 | 1 | 0.2 |

In all ledgers, old ones included, 5 of 94 third attempts merged. The old records are less exact.

### F20. What the failed attempt looked like predicts the retry

| The failed attempt | Count | Next attempt merged | Next attempt failed | No next attempt | Hours in these attempts | Hours in the next attempts |
| --- | --- | --- | --- | --- | --- | --- |
| The worker finished and the driver gate failed | 20 | 17 | 2 | 1 | 5.5 | 6.1 |
| The worker said `blocked` | 27 | 0 | 14 | 13 | 6.5 | 0.5 |
| The worker said `partial` | 6 | 0 | 4 | 2 | 1.3 | 0.1 |
| The worker reached the step timeout | 4 | 2 | 2 | 0 | 12.9 | 6.9 |
| The worker ran less than 5 seconds | 10 | 9 | 1 | 0 | 2.0 | 2.5 |

- A retry after "the gate disagrees with the worker" works: 17 of 19. The repair took about two minutes in most cases. This is what the loop is good for.
- A retry after `blocked` or `partial` never merged: 0 of 18. Each such retry is short (11 to 50 seconds for most), so the lost time is small. The real cost is the delay before the orchestrator looks.
- "No next attempt" means that somebody took the step over before the loop tried again.

### F21. The loop ran to `max_attempts` without a merge in 6 of 530 episodes

In each of the six, the worker said `blocked` or `partial` in the first or second attempt. The later attempts took 11 to 19 seconds each. So this case is rare and cheap in time. It is not where the hours go.

### F22. Worker timeouts are where the hours go

Four attempts reached the step timeout of 180 minutes. They took 12.9 hours, which is 46% of all time in failed attempts. One step reached the timeout three times in sequence and committed nothing: more than 9 hours. Among the 493 merged attempts, the worker took 1.5 minutes at the median, 23.5 minutes at the 95th percentile and 110 minutes at the most. The timeout was far above each attempt that ever merged.

### F23. The record shows no transient failure

All 67 failed attempts ended at the driver gate. None ended at the scope check, the contract check, the secret guard or the merge. No gate reached its timeout. A usage limit is not an attempt and is not in these numbers. The ten attempts with a worker time below 5 seconds are not explained by the record: the worker command did no work, and the gate failed and then passed. A flaky gate, a repair by hand between attempts and a stub worker command all fit. So "transient" has no measured share. It can be zero.

### F24. The driver does not read what the worker says

The prompt asks the worker to end with `STEP-RESULT: <step> done|partial|blocked`. Neither driver reads the line. The template tells the worker "do not retry" when the cause is outside the step, but the driver starts the next attempt.

### F25. The stop rules of the design, applied to the record

Table 3 of the tool applies the rules: no new worker after `blocked`, and none after `partial` or a timeout without a new commit. Result: 17 attempts not started, 7.2 hours not spent, and no merge by a worker lost. Most of the 7.2 hours are the two repeated timeouts of F22.

### What the data does not support

The retry loop as a whole is not the large cost. Most retries that fail are short. The larger costs are the long timeouts (F22) and the first attempts that end `blocked` after a long time (6.5 hours). The stop rules handle the first. The second is a planning cost: a step that cannot finish inside its `touches`. The plan preflight and the planner worksheet exist for it, and this plan does not change them.

## Assumptions

Each assumption has the step that tests it.

| Id | Assumption | Tested by |
| --- | --- | --- |
| A1 | Each host that runs a driver has Python 3.11 or later, so the helpers can read TOML with the standard library. | `01-levels` records the versions; the child audit checks each target. |
| A2 | The verbose output of `unittest` and a JUnit XML report give stable test IDs for the suites of the fleet. | `02-suite-ids`, then the pilot. |
| A3 | A check on tree T with command C gives the same result on the same host later. Installed packages and Docker images are outside the tree. | Not proven. The evidence record names the host platform. The design states the limit. |
| A4 | An orchestrator is available when a checkpoint fails, because the driver stops then. | The pilot counts checkpoint failures and the time to repair. |
| A5 | Workers run the gate more than one time in an attempt. | Not measured. See G1. |
| A6 | A consumer check can run offline in a scratch worktree of the consumer. | `08-contracts`, with the step front-matter contract as the first case. |
| A8 | The `STEP-RESULT` line of a worker is reliable enough to stop a step. A wrong `blocked` costs one look by the orchestrator. It cannot pass a step. | `03b-early-stop` counts the escalated steps by reason; the pilot reports how many the orchestrator sent back unchanged. |
| A7 | A shorter gate lowers tokens, because less test output enters the worker context and fewer attempts fail late. | The pilot reports attempts and tokens. A controlled token comparison needs a live plan. See G2. |

## Gaps

- **G1.** No record separates the worker's gate runs from its other work. Step `04-driver-evidence` adds the driver side. The worker side stays an estimate.
- **G2.** No before and after token measure exists for the same work. The replay and the pilot use script steps and a fake agent, which use no tokens. The first live plan after adoption gives an observation, not a controlled result.
- **G3.** The gate texts of the two deferred repositories were read on their default branches only. Their running plans can differ.
- **G5.** The tool pairs worker logs with attempts by their order. A lost log shifts the pairing for that step. Codex runs did not record tokens in the largest plan, so the retry numbers are hours, not tokens.
- **G6.** The cause of the ten attempts with a worker time below 5 seconds is not recorded (F23).
- **G4.** Hosted CI time for the new runner tests is unknown until step `20-verify`.

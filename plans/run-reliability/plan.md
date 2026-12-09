---
gist: "Read me when: you plan or run a long refactor and want fewer avoidable retries while keeping room for findings."
---

# Plan: reduce avoidable attempts on long runs

## Approach

Start with the [archived and in-flight evidence](evidence.md). A worker can discover that a change needs a shared fixture. The planner can often find that fixture before dispatch. A worker cannot predict what a later system audit will find. Give the orchestrator a cheap way to act on both cases.

**For the planner.** Start with the acceptance command. Trace one real example from source through generator, consumers, fixtures and final artifact. Put the files that must change in `touches`. Record which test setup may change and which expected behavior must hold. List shared resources beside the step. Use `scripts/plan_preflight.py` before launch and after changing the graph. The fleet rollout installs the same checker from `repo-template` at that path in every target. Both drivers discover it on the plan branch and run it automatically.

**For the orchestrator.** After a failure, read the first failing phase, the saved revision, the gate output and the worker’s Resume notes. Retry a repairable implementation error with that evidence. An obsolete contract needs a plan change. A new finding can become a new step ahead of the closing gate. Continue independent branches of work. Escalate changes to acceptance, delegated authority or budget to the owner.

**For the driver.** Make schedule decisions inspectable, report the outcome of the whole attempt and stop redispatch against a known obsolete contract. Keep the existing picker, worker routes, secret checks, gate authority and fanout audit chain. Use a shared Python helper for identical decisions when practical. Keep both driver entry points covered.

For example, a glossary generator reads a CSV and writes Markdown. A worker assigned only the Markdown can diagnose the omission and save the proposed rows. The orchestrator can authorize the CSV in a narrow follow-up, order it before the final check, and reuse those rows. The independent gate regenerates the glossary and checks for missing terms. The planner can prevent the missing-source retry next time. The audit still decides which terms readers need.

An orchestrator acting within the approved goal can add or split repair steps, adjust their dependencies, and record why. Its decision record names the finding, the saved work, the changed paths, the new gate and the final check that still applies. A repeat attempt needs a changed input, an actionable diagnostic or evidence of a transient failure. Switching models alone cannot resolve an omitted input path or a stale step base.

## Steps

| Step | Deliverable | Depends on |
| --- | --- | --- |
| [00b-pwsh-baseline](steps/00b-pwsh-baseline.md) | Repair: the existing PowerShell driver passes `tests/run-pwsh.sh` (added by the orchestrator) | None |
| [01-planner-guide](steps/01-planner-guide.md) | A planner worksheet and a worked example that runs with today’s picker | None |
| [02-explain-batch](steps/02-explain-batch.md) | Read-only batch preview with reasons and tests against the picker | None |
| [03-attempt-results](steps/03-attempt-results.md) | Durable attempt outcomes and correct gate exit information | 00b |
| [03b-report](steps/03b-report.md) | Counts of merges, retries and unknown outcomes in mixed ledgers | 03 |
| [04-resume-amendment](steps/04-resume-amendment.md) | Detect a stale retained contract before dispatch | 02, 03 |
| [04b-reconcile](steps/04b-reconcile.md) | Preserve committed work through an authorized amendment | 04 |
| [04c-target-preflight](steps/04c-target-preflight.md) | Invoke the committed target checker on launch, resume and plan changes | 04b |
| [05-orchestrator-guide](steps/05-orchestrator-guide.md) | A restart and amendment runbook exercised from a fresh checkout | 01, 03b, 04c |
| [06-replay](steps/06-replay.md) | Independent integrated replay, parity and before/after evidence | 05 |
| [06b-gate-log-parity](steps/06b-gate-log-parity.md) | Follow-up: the PowerShell driver keeps gate stderr in the named gate log (added by the orchestrator) | 06 |
| [07-prepare-rollout](steps/07-prepare-rollout.md) | Reconcile the owner inventory, pin the template, and prepare child seeds and verification | 06 |
| [07b-owner-pilot-change](steps/07b-owner-pilot-change.md) | Repair: owner decisions for an active-plan target and a third pilot target (added by the orchestrator) | 07 |
| [08-pilot](steps/08-pilot.md) | Run and publish the pilot children and verify their default branches | 07b |
| [09-pilot-lessons](steps/09-pilot-lessons.md) | Apply what the pilot found and assign every remaining target | 08 |
| [10a-routed-docs-variant](steps/10a-routed-docs-variant.md) | Repair: child recipe for targets with the routed-docs context layout (added by the orchestrator) | 09 |
| [10b-ci-trigger-check](steps/10b-ci-trigger-check.md) | Repair: accept only a CI workflow that runs on pull requests; Docker test image facts (added by the orchestrator) | 10a |
| [10c-docker-seed](steps/10c-docker-seed.md) | Repair: finish 10b; Docker facts in the child seed (added by the orchestrator) | 10b |
| [10-fleet](steps/10-fleet.md) | Run, verify and publish the remaining child loops in bounded waves | 09 |
| [11a-owner-exclusions](steps/11a-owner-exclusions.md) | Repair: owner exclusion of archived repositories and the coverage label (added by the orchestrator) | 10 |
| [11-coverage](steps/11-coverage.md) | Prove checker and runner coverage against the complete owner inventory | 11a |

## Parent loop and child loops

This plan is the parent. After the runner replay passes, it uses the existing fanout tool to drive one adoption loop per target needing work. The source is `repo-template` at `11adb408ed5b43cc79aca476c6a4cdb1eac663c9`. The deliverable is the checker on each remote default branch and evidence that Ralph actually used it. A seeded child, a successful local run or a green CI check alone cannot satisfy the parent gate. See the [rollout procedure](rollout.md) and the [earlier pilot](../archive/controls-rollout/steps/15-run-pilot.md).

## Parallelism

Steps 00b, 01 and 02 own disjoint files and run together. Only step 00b runs the shell suites. Step 03 waits for step 00b, because the PowerShell suite did not pass at the start (see the step 00b file). Step 03 runs both shell suites. Measure wall time with that load before increasing jobs. After step 03 merges, the report can run alongside step 04. Steps 04, 04b and 04c change the drivers in sequence. Step 05 owns shared navigation and the worker prompt. Step 06 tests the merged result. Start the pilot with two child loops and one worker per child. Use pilot timings to set fleet wave size.

## Start and resume

Use a stable runner checkout to drive this plan. Each worker tests the driver in its assigned worktree. Set the approved budget and executor in the launch environment. Choose a host with Git, Bash, Python 3, PowerShell 7 (`pwsh`) and the target’s pinned controls available to fresh worktrees. Check these before the unattended run. The PowerShell test harness exits zero on a missing interpreter, so the driver gates explicitly require it.

```bash
command -v pwsh
python3 scripts/check_context.py
python3 scripts/check_plan.py
python3 -I lib/pick_step.py ready plans/run-reliability --max 2
./ralph-looper --repo . --plan run-reliability --jobs 2
```

Run the same driver invocation after an interruption. Use the existing [routing guide](../../docs/routing.md) for usage-limit handoff and operator waits. Step 06 proves the runner changes. Steps 08 and 10 are operator gates. Resume the parent after each wave has published its verified results. Completion requires exit 0 and the inventory reconciliation in step 11.

## Acceptance and limits

Use fake workers, fixed inputs and separate counters for worker launches, gate runs, merged steps and new findings. Compare the same fixture and job count against the starting runner and the integrated runner. The stale-contract case must save at least one worker launch. The audit case must add a useful step, preserve the closing gate and finish after restart. Historical reports give context. They cannot measure the change on future production plans.

A test that starts a driver must first remove inherited `AGENT_CMD_*` and `LOCAL_AGENT_CMD` variables. The loop’s launch environment can set them, and the driver passes its environment to each gate. Without this, a gate can start a real agent. Keep runtime records outside Git. A legacy checkout can continue with a visible missing-checker diagnostic during adoption. It stays outstanding in fleet coverage. Preserve compatibility for ledgers without outcome records and worktrees from an earlier driver. A stale contract is about the assigned step and its eligibility. An unrelated sibling merge is routine. A worker may change a step file for its evidence, but it cannot authorize a change to its own gate or scope.

## Risks and decisions

- Over-serializing a plan can hide a bad ownership split. Prefer one writer for a generated artifact or a shared registry. Serialize a shared resource when isolation costs more than it saves.
- A green step can still leave a cross-step failure. Give the integrated final gate its own step and link new repair steps to it. Report a skipped or replaced gate with its disposition.
- A successful single-repo amendment can fail a fanout seed check. Keep the existing fanout rules, including their restrictions on changed gates and the set of seed steps. Use a separately verified follow-up plan for new child steps that the seed verifier cannot accept.
- Pin the checker and its proof fixtures from the template. Keep its conflict rules there. A pilot finding can change the rollout recipe. A change to checker semantics requires an upstream fix, a reviewed pin and new proofs for earlier targets.

---
gist: "Read me when: you want to adopt Ponytail's implementation and review ideas in ralph-looper and repo-template."
---

# Adopt focused implementation and review practices

## Design

Ask the planner to justify the work, trace existing behavior and choose the smallest complete change before fixing `touches` and gates. Give the worker the same order of choices and a way to escalate a plan that now needs a different scope. For review, require concrete evidence and record what was skipped. Use the existing role boundaries, [plan workflow](../../../docs/planning.md), [repair process](../../../docs/orchestration.md) and [publication workflow](../../../docs/prit.md).

Start review as an opt-in, local workflow. A fresh reviewer examines a fixed snapshot. The orchestrator records decisions and turns accepted critical or major findings into scoped repair steps. The operator controls review launches and publication. A small Python command checks the cycle’s evidence and limits. The normal runner executes and verifies any repair. Completion of the review cycle is one input to the operator’s decision to publish. Existing plans and `/prit` use their current entry points.

The template owns the shared instructions, `/review` and the shortcut scanner. The parent ships the Ralph-specific workflow and adopts the approved shared text and skill. Use the [template child seed](seeds/repo-template/plan.md) for the single cross-repository change. Record the exact template revision used. Rollout to existing repositories can use a later plan if the pilot warrants it.

The proposal draws on Ponytail’s implementation order, fresh review, decisions list and task benchmark. Write original text and code for the two projects. The attached comparison informs the priorities. Verify upstream sources and licensing before adapting any protected material. [Ponytail implementation skill](https://github.com/DietrichGebert/ponytail/blob/main/skills/ponytail/SKILL.md), [Ponytail review cycle](https://github.com/DietrichGebert/ponytail/blob/main/skills/ponytail-task-to-pr/SKILL.md), [Ponytail benchmark](https://github.com/DietrichGebert/ponytail/blob/main/benchmarks/results/2026-10-07-agentic.md).

## Steps

| Step | Deliverable | Depends on |
| --- | --- | --- |
| [01-planner-worker](steps/01-planner-worker.md) | Implementation choices, verification coverage and fresh handoffs | None |
| [02-review-cycle](steps/02-review-cycle.md) | Local review state with revision, evidence, round and cost checks | None |
| [03-review-runbook](steps/03-review-runbook.md) | Opt-in review and gated repair replay, including restart | 01, 02 |
| [04-control-probes](steps/04-control-probes.md) | Negative tests for critical review and plan controls | 03 |
| [05-benchmark-protocol](steps/05-benchmark-protocol.md) | Experiment design and go/no-go evidence | None |
| [06-template](steps/06-template.md) | Operator verifies the child on the published template and records its pin | None |
| [07-adoption](steps/07-adoption.md) | Adopt the template guidance, credit Ponytail and verify both entry points | 04, 05, 06 |

## Start and resume

Use a stable runner checkout and a clean target checkout at the reviewed plan commit. Run `python3 scripts/check_context.py` and `python3 scripts/plan_preflight.py plans/agent-engineering` in the target. Check that Python, Bash and PowerShell 7 are present for the closing gate. Use `./ralph-looper --repo "$TARGET" --plan agent-engineering --jobs 2` from the stable runner checkout. Launch and resume with the approved executor and budget. The worker prompt, plan branch and runtime records hold the resume state. The mock reviewer and worker in the replay use no network or model calls.

Steps 01, 02 and 05 own disjoint paths. Step 06 can wait for the operator while those steps run. Steps 03 and 04 use the cycle from step 02. Step 07 owns the full driver suites. Use the existing plan amendment procedure when a verified finding needs another path, and run preflight again after the amendment. Keep the closing gate dependent on any new repair.

At plan close, update this file’s links to `docs/` when moving the plan to `plans/archive/`. Regenerate the indexes and rerun the context and link checks before publication.

## Rollout decisions

| Proposal | Decision |
| --- | --- |
| Coding rules, evidence-based review and disclosures | Ship in both projects. Record omissions only when relevant to verification or risk. |
| Bounded PR review | Pilot as a local, operator-run review cycle. Use an explicit decision record and exact revisions. Keep publication in the current workflow. |
| Intentional shortcuts | Ship a deterministic, opt-in scanner in the template. |
| Mutation checks | Ship small suites with fixed mutations in scratch fixtures. Keep the existing gates and their assertions. |
| Instruction benchmark | Design the experiment here. Put the harness and authorized runs in a separate project. |
| Subagent lifecycle | Exercise the context handoff when a host supports fresh reviewers. Record unsupported or untested hosts. Consider adapters only after a repeatable missing-context failure. |
| Dashboard | Start with the existing CLI reports. Revisit when pilot operators identify a recurring question the reports cannot answer. |
| Native plugins | Revisit when a supported host cannot load the shared skill with the current repository layout, or installs show recurring drift. |

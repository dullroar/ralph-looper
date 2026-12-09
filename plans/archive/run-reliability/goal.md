# Goal: reduce avoidable attempts on long plans

## Ralph loop prompt

> Work on one assigned step of `run-reliability` in its step worktree. Read the repository’s `AGENTS.md`, this goal, the plan, and your step. Check the branch, prior commits and Resume notes. Use offline fixtures and a fake agent for runner development. Use the recorded child manifests and operator steps for the fleet rollout. Work inside `touches`. Run the exact gate and commit the result. The driver verifies scope, gate and merge. If a fact changes the plan, record the failing command, relevant revision, work saved and the smallest proposed change. Leave acceptance and scope changes to the orchestrator on the plan branch. Resume other independent work when a step waits.

## Goal

Let a planner find a likely failure before paying for a worker. Give an orchestrator enough evidence to choose between another attempt, an amendment, a follow-up and an owner decision. A long plan must still be able to discover work, add it, restart with another worker and finish against its original acceptance criteria.

## Done when

- A planner can preview the next batch and its constraints without launching a process for a worker or changing Git or runtime state.
- A retained worktree with an obsolete step contract consumes zero new model calls until reconciled. A verified recovery preserves the worker’s committed partial work.
- The report distinguishes passing a gate from merging a step on its first attempt. Old records with missing evidence remain readable.
- The documented commands work in a scratch repository. A fake-agent run adds an audit finding, stops, resumes, repairs it and passes the original closing gate. The replay record gives counts and results for Bash and PowerShell.
- Every owned repository in the reconciled fleet has the pinned template checker on its remote default branch. Both drivers use the target checker before dispatch. The parent accounts for the entire inventory and verifies the published results.

## Scope

The parent plan owns runner changes, the rollout seed and coverage. Each target that needs adoption gets a child Ralph loop in its own repository. The operator runs fanout and publishes child results through each repository’s authorized review process. A target already at the pinned version can supply equivalent default-branch evidence.

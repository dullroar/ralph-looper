# Goal: run the right tests at the right time

## Ralph loop prompt

> Work on one assigned step of `test-scheduling` in its step worktree. Read `AGENTS.md`, this goal, `plans/archive/test-scheduling/plan.md`, `plans/archive/test-scheduling/design.md` and your step. Check the branch, earlier commits and Resume notes. Use offline fixtures and a fake agent for runner development. Change only the paths in `touches`. Keep each invariant of the design. Run the tests that your step names while you work. Run the exact gate one time before you commit. Record the revision, the commands, the results and each skipped check in the step file. The driver verifies scope, gate and merge. If a fact changes the plan, record the failing command, the revision, the saved work and the smallest proposed change. Leave acceptance and scope changes to the orchestrator on the plan branch. Operator steps stay with the operator.

## Goal

A plan run spends less wall-clock time and fewer agent tokens on tests, and proves the same things as before. A step runs the focused tests that prove its change. The driver runs a broader regression check after a batch of merged steps. The driver runs the canonical full suite on a frozen integration revision at acceptance. The driver runs a broader check before the merge of a step that changes shared fixtures, test discovery, security controls or test infrastructure. Each check result names the exact revision, command and outcome, so that the driver can tell when a result is stale. The driver starts a new attempt only where a retry can help, and tells the orchestrator at once in the other cases.

## Done when

- Both drivers record each check with the revision, the command, the result, the time and the conditions. A read-only command reports if the acceptance evidence of a plan head is fresh, stale or missing, and why.
- A repository can declare its test levels in one file. A repository without the file runs as it does today, with one notice line.
- A step that changes a declared sensitive path does not merge until the declared broader level passes on that step.
- The full level runs on the frozen plan head when all steps are done. A pass on another revision, another command or another declaration does not count.
- A change to discovery, sharding, fixtures or caching has before and after timings and an exact comparison of test IDs. A lost test, a new duplicate or a new skip fails the check unless a reviewed record explains it.
- After a failed attempt, the driver does not start a worker again when the worker said that it is blocked, or when an attempt added nothing. The orchestrator gets one line with the reason.
- An offline replay with a fake agent shows the measured results of the [acceptance criteria](plan.md#acceptance-criteria) for Bash and PowerShell.
- `repo-template` has the declaration and the guidance. One downstream pilot has measured before and after results. Each remaining repository of the owner inventory has a recorded result: adopted, declaration only, not applicable, deferred or exempt.

## Scope

The parent plan owns the runner changes, the guides, the seeds and the coverage record. `repo-template` and each downstream target get a child plan through the fan-out tool. The operator runs fan-out and publishes each child through the review process of its repository.

## Out of scope

- `compliance_poc` and `reg-driven-los-poc`. Other plans run there now. The owner deferred both repositories. They keep a row in the coverage record.
- Four repositories that the owner exempted, because they do not build executable code. The names are in the operator record, outside Git.
- A faster test suite in a target. The fleet did that work on 2026-12-12. This plan changes when a suite runs, not what it has.
- A change to an acceptance criterion, a control, a pin or a required CI job of a target.
- Publication. Push, pull requests and merges stay with the operator.

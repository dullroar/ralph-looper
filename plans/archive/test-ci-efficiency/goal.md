# Keep full coverage with less repeated test work

## Ralph loop prompt

> Read AGENTS.md, this goal, the plan and the assigned step. Use the assigned
> worktree and stay within touches. Run the gate as written and commit. Record
> commands, outcomes, scope changes and gaps in the step. The driver verifies
> the gate. Keep raw timing files and logs outside Git.

## Done when

- Each test assertion and protected check has a verified path to the full gate.
- Shared setup is reused with isolated mutable state. Duplicate work has one
  owner, with a map from retired checks to the retained assertions.
- The PR gate requires explicit successful checks for the current candidate.
  Missing, stale, skipped and failed evidence blocks the merge helper.
- The plan records the current baseline, measured results, limits and follow-up.
  Repository memory records the practices as of December 2026.

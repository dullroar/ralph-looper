---
gist: "Read me when: you need to keep test coverage while removing redundant test and CI work."
---

# Test and CI efficiency

Apply the test inventory, fixture isolation and current-candidate checks from the LOS [test-gate performance](https://github.com/dullroar/reg-driven-los-poc/blob/b88ad3bd5de612fee1425f4543cf4039b6d05543/plans/test-gate-performance/plan.md) and [CI critical path](https://github.com/dullroar/reg-driven-los-poc/blob/b88ad3bd5de612fee1425f4543cf4039b6d05543/plans/ci-critical-path/plan.md) plans. Keep the existing controls, pins, and exact-head SHA guard. Measure the project-specific work before claiming an improvement. The [goal](goal.md) records the acceptance criteria.

## Steps

| Step | Depends on |
| --- | --- |
| [01-reuse-replay](steps/01-reuse-replay.md) | None |
| [02-ci-inventory](steps/02-ci-inventory.md) | None |
| [03-merge-evidence](steps/03-merge-evidence.md) | 02-ci-inventory |
| [04-verify](steps/04-verify.md) | 01-reuse-replay, 02-ci-inventory, 03-merge-evidence |

## Close

Run the normal full workflow. Record verified status and preserve the plan evidence. Archive the completed plan, regenerate indexes, and rerun context and link checks before publication. Record the exact hosted evidence before the merge decision.

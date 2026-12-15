---
gist: "Read me when: you need the result for each repository of the owner inventory, the denominator, or the first steps to adopt the test levels in the two deferred repositories."
---

# Coverage of the owner inventory

Criterion 9 of the [plan](../plan.md#acceptance-criteria): "Each repository has one row with a result and its evidence. No row is empty."

The operator keeps the rows (repository, result, evidence) outside Git, because some names are private. This record has the counts. The checker `fleet/check_coverage.py` produces them from the runtime directory and prints counts only.

## Denominator

- The owner inventory has 37 repositories. It was refreshed from GitHub on 2026-12-15.
- A repository leaves the denominator only by a recorded owner decision. None left.
- The checker fails if the inventory is more than 14 days old.

## Counts

| Result | Count | Meaning |
| --- | --- | --- |
| adopted | 22 | The fetched default branch has a declaration that validates, and the parity test. The merge of the receipt is on that branch. |
| declaration only | 7 | The declaration validates. There is no parity test, because the target has nothing in hosted CI to compare. |
| not applicable | 0 | No target needed the not-applicable path. |
| deferred | 3 | Two by the owner, and one where a plan runs now. No child starts beside a running plan. |
| exempt | 3 | By the owner. They do not build executable code. |
| excluded | 2 | Archived and read-only. One of them is also exempt, and the archive wins. |
| outstanding | 0 | The runner was the one open row. See below. |
| Total | 37 | Equal to the denominator. No row is missing. No repository has two rows. |

The pilot (`vips_mcp`) and the template (`repo-template`) are two of the 22 adopted repositories, and `ralph-looper` is one more. The other 26 published children are the fleet of step 18. Each of the 28 has a fan-out record that is done, and a publication receipt. The checker also reads the receipts: the merged tree equals the accepted tree, each check passed, and the merge commit is on the fetched default branch.

## The runner row

`ralph-looper` adopted through this plan branch. Until the owner published the plan, its declaration was not on its default branch, and the row was `outstanding` (adopted 21, outstanding 1 on 2026-12-15 in step 19). The plan was published on 2026-12-15 (pull request 31). The checker, run again on the fetched default branch, counts the row as `adopted`.

## Deferred by the owner

Two repositories wait for the end of their own plans: `compliance_poc` and `reg-driven-los-poc`. Their gate costs are the largest measured in the [findings](../evidence.md) (F3 and F4).

| Plan run | Gate attempts | Verification time | Part of the time | Median for one attempt |
| --- | --- | --- | --- | --- |
| `reg-driven-los-poc` / `demo-correctness` | 98 for 65 steps | 1042 minutes | 41% | 619 seconds |
| `compliance_poc` / `regaudit` | 29 for 20 steps | 198 minutes | 35% | 75 seconds |
| `compliance_poc` / `reg-driven-regimes` | 83 for 73 steps | 456 minutes | 24% | 16 seconds |

Plans with focused gates in `compliance_poc` (19 `regaudit-*` child plans) spent 2% to 10% of their time in verification.

First steps for the later adoption, after the running plans finish:

1. Read the gate text of each plan on the default branch again. The numbers above come from the default branches only (G3 of the findings).
2. Run the audit step of the fleet seeds: record the base commit, the CI commands, the suite time (three runs) and the test IDs.
3. Declare `full` from the audit. Declare `regression` from the fast host-side command. Add `escalate` rules for shared fixtures, test discovery and security controls. Each command must pass on the base commit first.
4. Add the parity test. Run the full level through the new driver and check that the evidence verdict is `fresh`.
5. Change the gates of new steps to focused gates. Keep the broad suite in the regression and full levels. Do not change a gate of a plan that runs.
6. Publish through the review process of the repository. Record the receipt. Move the row from `deferred` to `adopted`.

## Commands and results

- `python3 plans/archive/test-scheduling/fleet/check_coverage.py` printed adopted 21 and outstanding 1 in step 19 on 2026-12-15. Run again after the plan was published, the same day, it printed the counts above and `coverage: ok`.
- `python3 tests/test_fleet_coverage.py` tests the checker with synthetic inventories: complete, a missing row, a double row, an adopted target without a declaration, an old inventory, a missing receipt and a merge that is not on the default branch.
- Skipped check: the checker reads the local clones at their last fetch. It does not call GitHub. Risk: a default branch that moved after the last fetch is not seen. Next verification: fetch the clones, then run the checker again in step 20.

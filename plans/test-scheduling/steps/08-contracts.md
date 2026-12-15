---
id: 08-contracts
status: done
depends_on: [07-exclusive]
touches:
  - lib/contracts.py
  - lib/checkpoint.py
  - lib/evidence.py
  - lib/fanout.py
  - tests/test_contracts.py
  - tests/test_checkpoint.py
  - tests/test_evidence.py
  - tests/test_fanout.py
  - docs/fanout.md
lane: none
gate: python3 tests/test_contracts.py && python3 tests/test_checkpoint.py && python3 tests/test_evidence.py && python3 tests/test_fanout.py && python3 scripts/check_context.py
claimed_by: claude claude-sonnet-5-5
claimed_at: "2026-12-15T01:37:01Z"
evidence: gate passed 2026-12-15 (driver-verified)
---

# Trigger consumer checks when a shared contract changes

## Change

Implement the section "Cross-repository contracts" of the [design](../design.md).

- Write `lib/contracts.py`. `owed` writes one owed record for each consumer of a matched `[[contract]]` rule, with the producer tree. `run` discharges the records: for each consumer under `REPOS_ROOT`, make a scratch worktree of its default branch, set `CONTRACT_PRODUCER` to the producer candidate, and run the check that the consumer declares for the contract name. `status` lists owed and discharged records. The tool never pushes, never changes a checkout and never runs without `REPOS_ROOT` and `RALPH_WORK`.
- The owed check before the merge (step 05) runs the `check` command of the rule in the producer. Call it through `lib/checkpoint.py`, so that the drivers do not change in this step.
- Acceptance fails while a record is owed for the plan head. The message names the contract, the consumer and the command for the operator.
- `lib/fanout.py verify` requires a fresh acceptance record for the final commit of a child whose base has a declaration. A child without a declaration verifies as today.
- First real case: the step front matter. This plan adds `test_level`. Write `tests/test_contracts.py` so that it holds the expectations of the two consumers: the six required keys, and that an unknown key is accepted. Use fixture copies of the consumer rules, with their source commit in a comment.

Test with scratch producer and consumer repositories: a change that matches no rule, a matched rule with a passing and a failing consumer, a consumer that is not there, a consumer on a dirty checkout (the scratch worktree must not see the dirt), and acceptance before and after the discharge.

## Do not change

The fan-out rules for seeds, amendments and follow-ups. The gate.

## Done when

The gate passes. Record the revision, the commands, the results and each skipped check in this file.

## Resume notes

Work done (the driver records the verified status):

- `lib/contracts.py` (new): `owed`, `run`, `status`. `lib/checkpoint.py`: mode `contract` (producer check, then owed records) and the block in `acceptance`. `lib/fanout.py`: `check_acceptance` in `verify`.
- Fix found on the way: the `EVIDENCE` pattern of `lib/fanout.py` did not accept `at tree <sha>` that the drivers write since step 04. Seven existing tests of `tests/test_fanout.py` failed before this change. The pattern now accepts it.
- Gate commands run, all pass: `test_contracts.py` (11 tests), `test_checkpoint.py` (bash and pwsh), `test_evidence.py` (21 tests), `test_fanout.py` (14 tests), `scripts/check_context.py`.
- Design choice: an owed record names the commit of the step. A discharge covers each owed commit that is an ancestor of the candidate. This keeps the record valid after later merges change the tree.
- Skipped check: the fixture copies of the consumer rules cite `scripts/check_plan.py` of this repository (commit 3b5545126eb4f1a8670bdb208d27c1c4009acbe8). The checkouts of `repo-template` and `deterministic-controls` were not reachable, so their own commits are not cited. Remaining risk: a consumer copy that differs. Next verification: compare `REQUIRED` in each consumer with the fixture when the pilot child runs.
- Not done (outside `touches`): the drivers do not call `checkpoint.py contract` yet, and `test-levels.toml` still names `tests/test_explain_batch.py` as the check of `step-front-matter`. The step text says that the drivers do not change here.

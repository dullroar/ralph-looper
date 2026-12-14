---
id: 08-contracts
status: pending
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
claimed_by: ""
claimed_at: ""
evidence: ""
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

(none)

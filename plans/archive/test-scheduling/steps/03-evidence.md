---
id: 03-evidence
status: done
depends_on: []
touches:
  - lib/evidence.py
  - tests/test_evidence.py
lane: none
gate: python3 tests/test_evidence.py && python3 scripts/check_context.py
claimed_by: claude claude-sonnet-5-5
claimed_at: "2026-12-14T23:03:40Z"
evidence: gate passed 2026-12-14 (driver-verified)
---

# Write evidence records and give the freshness verdict

## Change

Write `lib/evidence.py` with the Python standard library only. It implements the sections "Evidence records" and "When evidence is stale" of the [design](../design.md).

- `tree WORKTREE`: print the tree of all tracked and untracked files that Git does not ignore, without a change to the index or the worktree of the caller. Use a temporary index file.
- `record`: append one record to `evidence.jsonl` in the work directory. Start a new line first if an interrupted writer left a partial line, as `lib/usage.py` does. Refuse a record without a tree, a level, a result or a command digest.
- `verdict --tree TREE --level LEVEL --command-digest D --declaration-digest D`: print `fresh`, `stale` or `missing`, and the first reason. Apply the six conditions of the design in order.
- `status REPO PLAN WORK`: the read-only report for the plan head: the verdict for acceptance, the last fresh record and the commits since it.
- A record never has log text, a prompt or a path outside the repository.

Test in scratch repositories: a clean pass, and each change of criterion 3 of the [plan](../plan.md#acceptance-criteria) one at a time. Test a partial last line, an empty file, a record of an older schema, and two writers at the same time. Test that `tree` gives the same value before and after a commit of the same content, and that it leaves `git status` unchanged.

## Do not change

The drivers. `lib/usage.py`. The gate.

## Done when

The gate passes. Record the revision, the commands, the results and each skipped check in this file.

## Resume notes

- Base revision: `bf665a5`. Gate: `python3 tests/test_evidence.py` (21 tests, OK) and `python3 scripts/check_context.py` (all ok).
- No check was skipped.
- Decisions: records carry `schema: 1`. A line that is not JSON, or has another schema, is ignored and counted. Contract checks use records with `kind` `owed` or `discharged` plus `contract` and `consumer`; step 08 may refine them. `status` uses the full level and the committed `HEAD` tree as the plan head.

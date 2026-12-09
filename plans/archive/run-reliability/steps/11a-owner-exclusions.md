---
id: 11a-owner-exclusions
status: done
depends_on: [10-fleet]
touches:
  - plans/run-reliability/fleet/render.py
  - plans/run-reliability/fleet/check_rollout.py
  - plans/run-reliability/fleet/rolloutlib.py
  - plans/run-reliability/fleet/test_rollout.py
  - plans/run-reliability/fleet/README.md
lane: none
gate: python3 plans/run-reliability/fleet/test_rollout.py && python3 scripts/check_context.py
claimed_by: claude cli-default
claimed_at: "2026-12-09T16:13:12Z"
evidence: gate passed 2026-12-09 (driver-verified)
---

# Accept an owner exclusion of an archived repository

## Change

This is a repair step. The orchestrator added it on 2026-12-09 after an owner decision.

The coverage gate reports two archived repositories as `outstanding`. An archived repository cannot receive a change. The owner decided to exclude both on the record. The tools have no decision kind for this.

Add the decision kind `exclude` to the owner decision record (`operator/owner-decisions.json`, read by `reconcile`):

```json
{"repo_id": 1, "name": "<repo>", "kind": "exclude", "reason": "<text>", "decided_by": "owner", "date": "YYYY-MM-DD"}
```

- `reconcile` gives an excluded row the disposition `excluded`, with the reason of the decision. Accept `exclude` only for a row that is archived in the snapshot. For any other row it is an error. A row that is not archived any more at a later reconcile is no longer excluded: classify it again.
- The denominator does not change. Every identity stays in the inventory. `inventory`, `prepared-fleet` and `coverage` count `excluded` as a separate group.
- The `coverage` gate passes when every row is `current` (verified at the fetched default branch) or `excluded` by a valid decision, and it rejects every other `outstanding` row as before. Its output names the counts: `current`, `newly adopted`, `already current`, `excluded`, `outstanding`.
- A result with one or more exclusions is not "full fleet coverage". Print `coverage: complete for N of M repositories; K excluded by owner decision` in that case. Print `full fleet coverage` only when nothing is excluded. Make the wording a fixed string so that the record can copy it.
- Add tests in `test_rollout.py`: an exclusion of an archived row passes; an exclusion of a row that is not archived is an error; a row that becomes unarchived is classified again; the coverage label with and without exclusions.

Do not write the decision record. The operator adds the two decisions after this step merges.

## Done when

The gate passes and the step records the commands, results and revision. Keep the gate and scope from the plan branch.

## Resume notes

(none)

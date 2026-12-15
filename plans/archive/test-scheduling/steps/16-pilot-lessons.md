---
id: 16-pilot-lessons
status: done
depends_on: [15-pilot-run]
touches:
  - plans/archive/test-scheduling/records/pilot-lessons.md
  - plans/archive/test-scheduling/seeds/fleet
  - plans/archive/test-scheduling/fleet
lane: none
gate: test -s plans/archive/test-scheduling/records/pilot-lessons.md && grep -q '^## Recommendation' plans/archive/test-scheduling/records/pilot-lessons.md && python3 plans/archive/test-scheduling/fleet/render.py --self-test && python3 scripts/check_context.py
claimed_by: claude claude-sonnet-5-5
claimed_at: "2026-12-15T15:16:54Z"
evidence: gate passed 2026-12-15 (driver-verified)
---

# Record the pilot results and assign each remaining target

## Change

Write `records/pilot-lessons.md`:

- Criterion 7 and 8 of the [plan](../plan.md#acceptance-criteria): expected, measured, pass or fail, from `records/pilot.tsv`.
- The tokens and the attempts for each merged step of the live pilot child, from its usage ledger (`python3 lib/report.py`). Say that this is an observation without a control.
- The escalated steps by reason, and how many the orchestrator sent back unchanged. The count of retries after `partial` with progress, and how many merged: keep or drop that retry.
- Each surprise: a command that the audit could not find, a rule that matched too much or too little, a time that the lock added.
- `## Recommendation`: start the fleet or not; the threshold between "short suite" and "long suite", from the measured overhead of a checkpoint; the handling of a target that has no hosted tests. Give one recommendation for each, with the number behind it.

Write the child seeds for each shape of the rollout table in `seeds/fleet/`. Write `fleet/render.py`: it reads the owner inventory and the audit facts from the runtime directory, assigns each target to a shape and writes the wave manifests there. The inventory and the manifests stay outside Git. `--self-test` runs the assignment on synthetic rows, one for each shape, the deferred, the exempt and the archived group.

Apply a pilot finding to the seeds here. A finding that changes the runner needs a repair step from the orchestrator, before the fleet.

## Do not change

The pilot records. The acceptance criteria. The gate.

## Done when

The gate passes. Record the revision, the commands, the results and each skipped check in this file.

## Resume notes

(none)

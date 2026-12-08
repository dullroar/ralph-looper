---
id: 09-pilot-lessons
status: pending
depends_on: [08-pilot]
touches:
  - plans/run-reliability/fleet
  - plans/run-reliability/records/pilot-lessons.md
lane: none
gate: python3 plans/run-reliability/fleet/test_rollout.py && python3 plans/run-reliability/fleet/check_rollout.py prepared-fleet && test -s plans/run-reliability/records/pilot-lessons.md
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Apply pilot lessons before the fleet waves

## Change

Inspect the two checker invocations, negative fixture output and published file digests. Record what changed in child steps, CI or budget and why. If a fix affects a pilot’s delivered behavior, verify that target again. Keep the original pilot bundle, digests and receipts reproducible. Record any amendment with the supported fanout operation.

Render numbered waves for every remaining target that needs change. Include a later catch-up wave for repositories with active plans, including the LOS pilot when necessary. Keep the current parent worktree and other running plans isolated. Use a separate child name and branch for the parent repo’s own checker adoption and reconcile overlapping CI changes before final proof. Classify new targets discovered at inventory refresh. The gate proves that pilot, fleet, already-current and outstanding rows partition the inventory exactly once and all wave rows use the supported schema.

## Done when

The gate passes. Record the revision, commands and observed results. Preserve the evidence needed to resume.

## Resume notes

(none)

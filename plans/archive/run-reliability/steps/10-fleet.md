---
id: 10-fleet
status: done
depends_on: [09-pilot-lessons]
touches:
  - plans/run-reliability/steps/10-fleet.md
lane: none
agent: operator
gate: python3 plans/run-reliability/fleet/check_rollout.py wave fleet
claimed_by: operator
claimed_at: "2026-12-09T15:49:46Z"
evidence: gate passed 2026-12-09 (operator step, driver-verified)
---

# Run and publish each remaining adoption loop

## Change

Operator step. Run each numbered wave and catch-up wave as described in [the rollout procedure](../rollout.md). Derive the expected waves from the reconciled inventory. Retain each target’s seed and runtime state on restart. Reuse verified children. Resolve drift, a failing target or a real new constraint on that target while unrelated waves proceed.

Verify and publish the child results under the target’s normal policy. Capture proof on each remote default branch. The gate checks every expected fleet wave and each adoption target. It can accept zero remaining waves only when the verified pilot and already-current sets cover the entire inventory. A dirty checkout, an active project or an unmerged child stays outstanding. Report the specific blocker if it persists.

## Done when

The gate passes. Record the revision, commands and observed results. Preserve the evidence needed to resume.

## Resume notes

(none)

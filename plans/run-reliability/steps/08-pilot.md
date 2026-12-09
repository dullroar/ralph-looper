---
id: 08-pilot
status: done
depends_on: [07b-owner-pilot-change]
touches:
  - plans/run-reliability/steps/08-pilot.md
lane: none
agent: operator
gate: python3 plans/run-reliability/fleet/check_rollout.py wave pilot
claimed_by: operator
claimed_at: "2026-12-09T14:10:54Z"
evidence: gate passed 2026-12-09 (operator step, driver-verified)
---

# Run and publish the pilot child loops

## Change

Operator step. Choose two distinct targets that need the checker. Include a template-based project and a different layout when both exist. Run the pilot from the prepared bundle with the integrated runner from step 06. Follow [the wave commands](../rollout.md). Pass the canonical template pin and existing child tests through the seed. Limit the pilot to two child processes and one worker per child. Let unaffected children finish on a partial failure.

Verify child gates, review the diffs and use each target’s authorized publication process. Capture target head, PR and fetched default-branch proof. Keep credentials in the operator environment. The gate reads the frozen pilot assignments, fanout records, publication evidence and fresh-checkout probe results. An empty pilot or a seeded-only target cannot pass. If inventory shows fewer than two repositories require installation, record that evidence and adapt pilot size to the actual denominator.

Owner decision, 2026-12-09: the pilot has three targets. The two targets that already ran stay. The owner added one more template-based target, which has a pending plan that has not started. Step 07b gives the tools for this. The operator records the decision outside Git in `operator/owner-decisions.json`.

## Done when

The gate passes. Record the revision, commands and observed results. Preserve the evidence needed to resume.

## Resume notes

(none)

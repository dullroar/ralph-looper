---
id: 17-owner-go
status: done
depends_on: [16-pilot-lessons]
touches:
  - plans/archive/test-scheduling/records/owner-go.md
lane: none
agent: operator
gate: test -s plans/archive/test-scheduling/records/owner-go.md && grep -q '^approved-on: 20' plans/archive/test-scheduling/records/owner-go.md && grep -q '^fleet: \(go\|stop\)$' plans/archive/test-scheduling/records/owner-go.md && grep -q '^threshold-seconds: [0-9]' plans/archive/test-scheduling/records/owner-go.md
claimed_by: operator
claimed_at: "2026-12-15T15:42:42Z"
evidence: gate passed 2026-12-15 (operator step, driver-verified)
---

# Record the owner decision about the fleet

## Change

Operator step. The owner reads `records/pilot-lessons.md` and decides. Write `records/owner-go.md` with these lines and commit it on the plan branch. Write no personal name.

```text
approved-on: <date>
fleet: go
threshold-seconds: <number>
no-hosted-tests: <declare only | add a CI job | decide for each target>
```

If the decision is `fleet: stop`, the orchestrator records the reason and amends steps 18 and 19 so that each target has the row `not started, owner decision`.

## Done when

The gate passes.

## Resume notes

(none)

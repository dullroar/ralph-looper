---
id: 01-audit
status: pending
depends_on: []
touches:
@AUDIT_TOUCHES@lane: none
requirements: [R1]
agent: script
run: python3 plans/adopt-plan-preflight/tools/child.py audit
gate: python3 plans/adopt-plan-preflight/tools/child.py check-audit
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Audit the base

Record the base, the checker before the change, the workflows and the project checks.

## Resume notes

(none)

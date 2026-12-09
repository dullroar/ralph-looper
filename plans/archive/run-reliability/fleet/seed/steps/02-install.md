---
id: 02-install
status: pending
depends_on: [01-audit]
touches:
@INSTALL_TOUCHES@lane: none
requirements: [R1]
agent: script
run: python3 plans/adopt-plan-preflight/tools/child.py install
gate: python3 plans/adopt-plan-preflight/tools/child.py check-install
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Install the pinned checker

Copy the checker, its tests and fixtures byte for byte.

## Resume notes

(none)

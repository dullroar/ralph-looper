---
id: 04-verify
status: pending
depends_on: [03-integrate]
touches:
@VERIFY_TOUCHES@lane: none
requirements: [R1]
agent: script
run: python3 plans/adopt-plan-preflight/tools/child.py verify
gate: python3 plans/adopt-plan-preflight/tools/child.py check-verify@EXTRA_GATE@
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Verify the installed checker

Run the clean fixture, both conflict fixtures, the repository plans and the driver probes. The operator passes `RALPH_RUNNER`.

## Resume notes

(none)

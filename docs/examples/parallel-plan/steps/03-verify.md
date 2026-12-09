---
id: 03-verify
status: pending
depends_on: [01-api, 02-web]
touches:
  - plans/parallel-plan/out/registry.json
lane: none
agent: script
run: python3 -I plans/parallel-plan/tools/registry.py build
gate: python3 -I plans/parallel-plan/tools/registry.py check
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Verify and combine the fragments

Build the registry. The command fails on a duplicate key or a missing producer.

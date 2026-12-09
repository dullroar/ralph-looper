---
id: 01-api
status: pending
depends_on: []
touches:
  - plans/parallel-plan/fragments/api.json
lane: none
agent: script
run: python3 -I plans/parallel-plan/tools/registry.py fragment api
gate: python3 -I plans/parallel-plan/tools/registry.py check-fragment api
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Produce the API fragment

Generate the fragment from `plans/parallel-plan/src/api.csv`.

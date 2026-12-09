---
id: 02-web
status: pending
depends_on: []
touches:
  - plans/parallel-plan/fragments/web.json
lane: none
agent: script
run: python3 -I plans/parallel-plan/tools/registry.py fragment web
gate: python3 -I plans/parallel-plan/tools/registry.py check-fragment web
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Produce the web fragment

Generate the fragment from `plans/parallel-plan/src/web.csv`.

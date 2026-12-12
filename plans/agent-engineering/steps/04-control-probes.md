---
id: 04-control-probes
status: pending
depends_on: [03-review-runbook]
touches:
  - tests/test_review_cycle.py
  - tests/test_resume_amendment.py
lane: none
gate: python3 tests/test_review_cycle.py && python3 tests/test_resume_amendment.py && python3 scripts/check_context.py
---

# Verify critical controls with fixed mutations

Add a small set of repeatable mutations to fixtures in the existing tests. Run the same commands on the clean and changed fixtures. Use the normal entry points. Never write the mutations into the working plan or its tests while they run.

- Change the candidate after the final review while leaving its earlier gate evidence in place. The publication handoff must stay blocked.
- Remove a material finding’s disposition or replace its repair gate result with a skip. The cycle must stay open.
- Change the retained step’s gate or allowed paths independently of its authorization. The runner must report the contract change before redispatch. Reuse the existing amendment fixture and add only a case it does not cover.

Assert exit status and cause. Show at least one clean control case per test path, so a broken setup cannot count as catching a mutation. Record the named cases, detected changes and any surviving or untested cases. Use the existing CI commands for these files.

---
id: 03-review-runbook
status: pending
depends_on: [01-planner-worker, 02-review-cycle]
touches:
  - docs/orchestration.md
  - docs/prit.md
  - tests/test_runbook.py
lane: none
gate: python3 tests/test_runbook.py && python3 tests/test_review_cycle.py && python3 scripts/check_context.py
---

# Show a fresh review and a scoped repair

Add a copyable example to the orchestrator guide. Show how to prepare a read-only packet for a fresh reviewer, record the decision, amend the plan with a scoped repair, run it through the existing gate, and review the new candidate. Use the shared skill after adoption. For a PR, the operator fetches and checks the exact base and head. If the operator imports host review threads, read every page. An incomplete collection must remain visible. Link from `docs/prit.md` to the optional workflow. An operator who wants review after PR creation uses the existing open and merge steps separately.

Extend the runbook’s executable replay. Use scratch repositories and fake review results, plus a script step or fake worker for the repair. Strip inherited agent overrides and credential variables from subprocesses, as appropriate for the fixture. Show a genuine fixture failure, a decision to repair it, a repeated claim that lacks new evidence, and restart before the new review. Assert that the gate on the repaired revision passes and that the old review cannot clear it. Test an incomplete packet, including missing rules or revision, and record the diagnostic. This tests what the fresh reviewer receives. Record actual host lifecycle behavior separately if a host is exercised.

Record the gate result, the inputs supplied to the fresh session, and which hosts were exercised. Use Resume notes for anything that prevents the replay.

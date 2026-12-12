---
id: 02-review-cycle
status: pending
depends_on: []
touches:
  - lib/review_cycle.py
  - tests/test_review_cycle.py
  - .github/workflows/context.yml
lane: none
gate: python3 tests/test_review_cycle.py && python3 scripts/check_context.py
---

# Check a local review cycle and its limits

Build a small Python CLI with standard-library dependencies. It reads and updates an explicit cycle record in the existing work directory. Use it from either shell with the same arguments and outcomes. Put the tests in the existing runner job in CI. Keep the scripts that run plans, publish branches and manage PRs outside this change.

- Bind a cycle to a plan or PR and record the full base and candidate commit IDs for each round. Pin the acceptance contract for the round. Save a reference to the independent reviewer’s findings, files and paths examined, checks run or skipped, and remaining risk. Keep the packet free of implementation chat and credentials. A dry review of a dirty working tree uses the standalone skill and remains distinct from a review of the committed candidate.
- Require a stable finding ID, severity, affected requirement or invariant, code location, concrete failing scenario, consequence, minimum repair and verification. Save the orchestrator’s decision with the reason and evidence. Give later reviewers the prior decisions. Reopen a decided finding only with new evidence. Track optional improvements separately. Accepted critical and major findings need a gated repair and another independent review. A subsequent round can confirm the fix only on the current base and head.
- Require an explicit positive round limit and a cost envelope at cycle creation. The pilot ceiling is three rounds. A paid pilot needs owner approval and an enforceable pre-launch cost limit for the executor. Reserve each launch’s bound against the cycle balance before launch. Keep reservations across restart. Missing usage keeps the reservation charged and pauses further paid launches until reconciled. Zero-cost fake or local runs can use a zero-dollar envelope. Treat a changed head, invalid record, incomplete review, failed gate or exhausted limit as a distinct outcome with a next action. Never infer a clean round from silence or a timeout.
- Keep one active round per cycle. Reject duplicate reservations. Write updates atomically and fail closed on invalid state. The controller records and checks evidence. It starts no model, executes no finding text and runs no GitHub write. The operator launches the fresh reviewer and verifies exact-head checks. Only a complete review of the current candidate with passing checks and no unresolved critical or major findings is ready for the operator.

Test a fresh cycle, two rounds with a repair, a changed base and head, duplicate findings with and without new evidence, a missing decision, a skipped required check, duplicate launch, crash and resume, unknown cost, exhausted rounds and cost, malformed input and a zero-cost fake run. Record the command and exit result in the step file.

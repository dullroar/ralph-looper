---
id: 02-review-cycle
status: done
depends_on: []
touches:
  - lib/review_cycle.py
  - tests/test_review_cycle.py
  - .github/workflows/context.yml
lane: none
gate: python3 tests/test_review_cycle.py && python3 scripts/check_context.py
claimed_by: codex gpt-6.1-terra
claimed_at: "2026-12-12T15:54:58Z"
evidence: gate passed 2026-12-12 (driver-verified)
---

# Check a local review cycle and its limits

Build a small Python CLI with standard-library dependencies. It reads and updates an explicit cycle record in the existing work directory. Use it from either shell with the same arguments and outcomes. Put the tests in the existing runner job in CI. Keep the scripts that run plans, publish branches and manage PRs outside this change.

- Bind a cycle to a plan or PR and record the full base and candidate commit IDs for each round. Pin the acceptance contract for the round. Save a reference to the independent reviewer’s findings, files and paths examined, checks run or skipped, and remaining risk. Keep the packet free of implementation chat and credentials. A dry review of a dirty working tree uses the standalone skill and remains distinct from a review of the committed candidate.
- Require a stable finding ID, severity, affected requirement or invariant, code location, concrete failing scenario, consequence, minimum repair and verification. Save the orchestrator’s decision with the reason and evidence. Give later reviewers the prior decisions. Reopen a decided finding only with new evidence. Track optional improvements separately. Accepted critical and major findings need a gated repair and another independent review. A subsequent round can confirm the fix only on the current base and head.
- Require an explicit positive round limit and a cost envelope at cycle creation. The pilot ceiling is three rounds. A paid pilot needs owner approval and an enforceable pre-launch cost limit for the executor. Reserve each launch’s bound against the cycle balance before launch. Keep reservations across restart. Missing usage keeps the reservation charged and pauses further paid launches until reconciled. Zero-cost fake or local runs can use a zero-dollar envelope. Treat a changed head, invalid record, incomplete review, failed gate or exhausted limit as a distinct outcome with a next action. Never infer a clean round from silence or a timeout.
- Keep one active round per cycle. Reject duplicate reservations. Write updates atomically and fail closed on invalid state. The controller records and checks evidence. It starts no model, executes no finding text and runs no GitHub write. The operator launches the fresh reviewer and verifies exact-head checks. Only a complete review of the current candidate with passing checks and no unresolved critical or major findings is ready for the operator.

Test a fresh cycle, two rounds with a repair, a changed base and head, duplicate findings with and without new evidence, a missing decision, a skipped required check, duplicate launch, crash and resume, unknown cost, exhausted rounds and cost, malformed input and a zero-cost fake run. Record the command and exit result in the step file.

## Worker notes

The controller uses `python3 lib/review_cycle.py COMMAND RECORD --input EVENT.json`.
The input is a JSON object. The command supplies its event type. The record is
an event log outside the repository. The test fixtures show complete inputs.

- `init`: `target`, `round_limit`, and decimal-string `budget`.
- `reserve`: `launch_id`, full `base` and `head`, `contract`,
  `required_checks`, decimal-string `bound`, `owner_approved`, and
  `enforceable_limit`.
- `complete`: `launch_id`, `packet`, and decimal-string `usage` or null.
  The packet has `complete`, `base`, `head`, `contract`, `reviewer`,
  `findings_ref`, `files`, `paths`, `checks`, `remaining_risk`, `findings`,
  and `confirmations`. Checks map names to `pass`, `fail`, or `skipped`.
- `decide`: `id`, `decision`, `reason`, and `evidence`.
- `repair`: `id`, `base`, `head`, `gate`, and `gate_evidence`.
- `abandon`: `launch_id`, `reason`, and `usage` or null.
- `reconcile`: `launch_id`, `usage`, and `evidence`.

Use `status RECORD --base FULL_BASE --head FULL_HEAD` to get the outcome,
next action, and prior decisions as JSON. Status exits 0 for ready, 2 for a
valid non-ready state, and 1 for invalid input. Other commands exit 0 after
an update and 1 when rejected. The operator supplies the exact commit IDs,
verifies the evidence, and gives prior decisions to the independent reviewer.
The controller does not verify Git or enforce an executor cost limit itself.
Findings with severity `improvement` remain in the packet as optional items.
Their decisions are optional and do not block readiness or a later round.
For a failed or skipped required check, status names the check. It directs the
operator to resolve the findings and checks and reserve a new review, or to
escalate when the round limit is exhausted. A completed packet is immutable.
Amounts have at most 12 whole digits and six fractional digits. This keeps
arithmetic exact for the pilot's maximum of three rounds. The record has a
sibling `.lock` directory during each operation. If a process stops without
removing it, confirm that no controller process uses the record, then remove
the empty lock directory before retrying. A lock conflict fails closed.

Verification: `python3 tests/test_review_cycle.py && python3 scripts/check_context.py`
exited 0 (13 tests). The tests use local fake evidence and do not launch a reviewer.

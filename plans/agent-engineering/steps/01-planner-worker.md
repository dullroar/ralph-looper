---
id: 01-planner-worker
status: pending
depends_on: []
touches:
  - docs/planning.md
  - lib/PROMPT.md
lane: none
gate: python3 scripts/check_context.py && python3 tests/test_runbook.py
---

# Give planners and workers an implementation order

- In `docs/planning.md`, start with the requested outcome and acceptance command. Check whether work is necessary. Look for existing repository code, then standard library or platform features, then an installed dependency. Write the smallest complete change when those options do not fit. Remove obsolete code when the callers and contract permit it. Add dependencies or abstractions only for a concrete need. Trace callers, data and failure paths before fixing the scope. Keep validation, security, accessibility, error handling and protected expectations intact.
- Put a short reminder in `lib/PROMPT.md` at the point where the worker chooses how to implement a step. Keep it usable for targets that predate the new template. If the evidence calls for a change to scope or acceptance, the worker saves what it found and asks the orchestrator to use the existing amendment process.
- Record checks that were skipped, the reason, the remaining risk and the next verification when those details matter. Reuse step evidence and Resume notes. The driver’s gate result stays authoritative. Avoid an extra report on routine success.
- For approved delegation, document a handoff that names the exact revision, task and source rules, scope, checks and permitted tools. Ask the new session to confirm the revision and rule sources. A host which cannot supply the handoff needs a direct fresh session or an explicit gap in the evidence.

Record the gate result and a walkthrough of one existing planner example using the new order. Use Resume notes for any open item.

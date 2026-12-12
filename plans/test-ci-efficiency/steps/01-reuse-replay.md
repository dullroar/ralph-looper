---
id: 01-reuse-replay
status: pending
depends_on: []
touches:
  - tests/test_runbook.py
lane: none
gate: python3 tests/test_runbook.py && RUNBOOK_DRIVER=pwsh python3 tests/test_runbook.py Runbook.test_review_repair_replay && python3 scripts/check_context.py
---

# Reuse the runbook repair fixture

The runbook executes the same scratch plan setup, failing launch, amendment,
repair and closing gate in two default cases. Trace each assertion and list
which one the retained review replay will own. Keep the documented replay
method and CLI name. Fold the distinct early refusal, retained status, launch
count, final status and amendment checks into the retained replay. Preserve
the real gate, restart and explicit shell selection. Keep the planner and
operator-wait cases separate. Prove both shell paths and record comparable
local timing on the before and after trees. Do not turn two distinct cases
into one if their assertions cannot be preserved.

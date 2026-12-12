---
id: 01-reuse-replay
status: done
depends_on: []
touches:
  - tests/test_runbook.py
lane: none
gate: python3 tests/test_runbook.py && RUNBOOK_DRIVER=pwsh python3 tests/test_runbook.py Runbook.test_review_repair_replay && python3 scripts/check_context.py
claimed_by: codex gpt-6.1-terra
claimed_at: "2026-12-12T16:58:23Z"
evidence: gate passed 2026-12-12 (driver-verified)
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

## Evidence

- Retired `Runbook.test_defect_amendment_and_recovery`; its owner is
  `Runbook.test_review_repair_replay`. The documented replay CLI is unchanged.
- The retained replay checks the setup and launch output, the initial closing
  status and one launch, the failing evidence output, amendment and validation
  output, and the early reconciliation refusal. After resume, it checks the
  repair is done, the closing step is pending, and its launch count is still
  one. After reconciliation and finish, it checks the closing step is done and
  its launch count is one. `run_block` retains the documented exit and ordered
  output assertions for each block. The replay also retains the real closing
  gate, review restart and stale-head checks. The planner and wait tests remain
  separate. The selected driver runs launch, early refusal, resume, reconcile
  and finish.
- On the same local host, one run of the exact gate before the change took
  32.96 seconds wall time: the default suite ran 6 tests in 11.723 seconds and
  the PowerShell replay ran 1 test in 20.437 seconds. After the change it took
  29.34 seconds: the default suite ran 5 tests in 7.792 seconds and the
  PowerShell replay ran 1 test in 20.753 seconds. Both runs passed, with
  PowerShell telemetry disabled. These are single local observations, not a
  hosted CI comparison.

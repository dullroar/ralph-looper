---
id: 06-replay
status: done
depends_on: [05-orchestrator-guide]
touches:
  - tests/test_long_run.py
  - plans/run-reliability/records/verification.md
  - .github/workflows/context.yml
lane: none
gate: python3 tests/test_target_preflight.py && python3 tests/test_long_run.py && python3 tests/test_explain_batch.py && python3 tests/test_resume_amendment.py && python3 tests/test_runbook.py && python3 tests/test_report.py && python3 tests/test_fanout.py && bash tests/run.sh && command -v pwsh && bash tests/run-pwsh.sh && python3 scripts/check_context.py
claimed_by: claude cli-default
claimed_at: "2026-12-09T02:56:38Z"
evidence: gate passed 2026-12-09 (driver-verified)
---

# Replay a long plan failure and a productive amendment offline

## Change

Run from a clean integrated checkout. Build a small temporary Git target with a fake worker, two independent writers and a final audit. Stop after saving partial work. Introduce an authorized scope amendment, restart with a different worker identity and count dispatches. Trigger a real new audit finding. Attach a repair ahead of the closing gate and resume without a person, network, API keys or publication. Preserve the original gate and require the final artifact to pass it. Add a negative replay that withholds the repair and must fail. Use step transitions and process interruption to represent a multi-day run without sleeping for a day.

Compare the old runner at `169789e` and the integrated runner against identical inputs and job count in separate scratch trees. Count actual fake worker invocations, verified merges, gate executions, repeated stale attempts and new repair steps. Put the commands, revisions, denominators, output summaries and differences in `records/verification.md`. Demonstrate at least one saved invocation in the stale case, unchanged gate text, preserved work and a completed audit in the new case. Verify that a timeout, skipped platform test, unmerged step or blocked run cannot appear as successful. Record machine timings as observations only.

Add the new offline regressions to the existing runner-tests CI job. Execute both real drivers with PowerShell installed. Keep every existing check and pin. Run the documented planner workflow on a target with and without template preflight. Record checker discovery and invocation through both drivers. Confirm a latent conflict stops the first worker, a corrected plan runs, and the legacy case reports the missing checker. Record the tested runner revision for the pilot and fleet.

## Done when

The gate passes and the step records the commands, results and revision. Keep the gate and scope from the plan branch.

## Evidence

Tested runner revision: `1117585`. Test and CI revision: `dc4ec91`. PowerShell 7.7.1. Date: 2026-12-08.

The commands, results and counts are in the [verification record](../records/verification.md). All parts of the gate passed when each ran alone. The driver runs the exact gate.

## Resume notes

No work remains. The verification record has one observation for the orchestrator about the PowerShell gate log.

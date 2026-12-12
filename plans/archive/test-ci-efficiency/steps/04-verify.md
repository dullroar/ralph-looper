---
id: 04-verify
status: done
depends_on: [01-reuse-replay, 02-ci-inventory, 03-merge-evidence]
touches:
  - memory/test-ci-efficiency.md
  - memory/AGENTS.md
  - plans/test-ci-efficiency/verification.md
lane: none
gate: python3 scripts/check_context.py && python3 scripts/plan_preflight.py --all && python3 tests/test_runner_inventory.py && python3 tests/test_prit_ci.py
claimed_by: codex gpt-6.1-terra
claimed_at: "2026-12-12T17:12:31Z"
evidence: gate passed 2026-12-12 (driver-verified)
---

# Record coverage, measurements and maintenance rules

Use focused evidence already recorded by the prior gates. Run a full local
pass of the workflow runner groups and explicit PowerShell replay. Record the
inventory, exits, untouched safeguards, and named tests that own any retired
assertions. Record measured local or hosted baselines, timing conditions,
critical path expectations, and any external measurement still pending.
Write durable agent guidance in memory/ about measuring first, only reusing
immutable setup, distinct evidence ownership, exactly-once discovery and
current-revision merge checks. Include applicable repository commands and
December 2026 scope. Regenerate indexes.

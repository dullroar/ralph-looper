---
id: 11-coverage
status: blocked
depends_on: [10-fleet]
touches:
  - plans/run-reliability/records/preflight-coverage.md
lane: none
gate: python3 plans/run-reliability/fleet/check_rollout.py coverage && test -s plans/run-reliability/records/preflight-coverage.md && python3 scripts/check_context.py
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Reconcile every repository against its published result

## Change

Compare a refreshed authenticated owner inventory with the frozen one. Extend the rollout for additions. Record renames, transfers and archived or inaccessible repositories explicitly. Reconcile every expected repository ID to its current remote default-branch revision, exact canonical checker digest and probe evidence. Verify the runner integration on the same published content. Include both the template and the parent target. Reconcile the parent’s checker and CI integration with the runner implementation before closing.

Write counts of discovered, newly adopted, already current and outstanding repositories. Give a reproducible verification command, source pin and manifest digest. Keep private identifiers and per-repo operator receipts in the protected runtime bundle. The gate must reject missing rows, unresolved exclusions, local-only installs, drift after publication and empty inventories. Full adoption requires zero outstanding. If the owner changes scope, preserve the original denominator and report the exception separately. A narrower result must never be labeled full fleet coverage.

## Done when

The gate passes. Record the revision, commands and observed results. Preserve the evidence needed to resume.

## Resume notes

(none)

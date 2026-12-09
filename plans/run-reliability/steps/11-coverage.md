---
id: 11-coverage
status: done
depends_on: [11a-owner-exclusions]
touches:
  - plans/run-reliability/records/preflight-coverage.md
lane: none
gate: python3 plans/run-reliability/fleet/check_rollout.py coverage && test -s plans/run-reliability/records/preflight-coverage.md && python3 scripts/check_context.py
claimed_by: claude cli-default
claimed_at: "2026-12-09T17:36:07Z"
evidence: gate passed 2026-12-09 (driver-verified)
---

# Reconcile every repository against its published result

## Change

Compare a refreshed authenticated owner inventory with the frozen one. Extend the rollout for additions. Record renames, transfers and archived or inaccessible repositories explicitly. Reconcile every expected repository ID to its current remote default-branch revision, exact canonical checker digest and probe evidence. Verify the runner integration on the same published content. Include both the template and the parent target. Reconcile the parent’s checker and CI integration with the runner implementation before closing.

Write counts of discovered, newly adopted, already current and outstanding repositories. Give a reproducible verification command, source pin and manifest digest. Keep private identifiers and per-repo operator receipts in the protected runtime bundle. The gate must reject missing rows, unresolved exclusions, local-only installs, drift after publication and empty inventories. Full adoption requires zero outstanding. If the owner changes scope, preserve the original denominator and report the exception separately. A narrower result must never be labeled full fleet coverage.

## Done when

The gate passes. Record the revision, commands and observed results. Preserve the evidence needed to resume.

Owner decisions, 2026-12-09: the two archived repositories are excluded on the record (step 11a adds the decision kind). The Spanish edition and this repository adopt the checker now in catch-up wave `fleet-08`. The operator writes `operator/owner-inventory-final.json`; it exists now. Copy the coverage label of the gate into the record. Do not call a result with exclusions "full fleet coverage".

## Resume notes

(none)

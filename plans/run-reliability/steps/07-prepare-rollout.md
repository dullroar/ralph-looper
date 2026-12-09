---
id: 07-prepare-rollout
status: done
depends_on: [06-replay]
touches:
  - plans/run-reliability/fleet
  - plans/run-reliability/records/preflight-baseline.md
lane: none
gate: python3 plans/run-reliability/fleet/test_rollout.py && python3 plans/run-reliability/fleet/check_rollout.py inventory && python3 scripts/check_context.py
claimed_by: claude cli-default
claimed_at: "2026-12-09T03:08:24Z"
evidence: gate passed 2026-12-09 (driver-verified)
---

# Prepare the parent inventory, child seeds and proof

## Change

Follow [the rollout procedure](../rollout.md). Reconcile the operator-provided owner snapshot with the repository registry and clone origins. Freeze stable repository identities, actual default branches and base SHAs. Include the source and the parent repository. Produce a disposition for every identity. Prove already-current targets at their fetched base. Keep missing, busy, inaccessible or archived targets visible. Record the template commit and digests of the checker, tests and fixtures. Put only the aggregate baseline and public examples in the tracked record.

Under `fleet/`, write the child plan seed, a small manifest renderer and the independent verifier `check_rollout.py`. Reuse `lib/fanout.py` for provisioning, dispatch, resume and verification. Render deterministic wave bundles and private identifiers under the external runtime root. Keep inventory and manifest digests across restarts. Derive the full frozen denominator from the authoritative snapshot, independently of the wave files. Target-specific routes, CI paths and gates come from the actual base.

Write `test_rollout.py` using disposable Git remotes. Cover duplicate aliases, a private target, a non-template checkout, a current checker, a divergent copy, an active foreign plan, a missing remote, a skipped row and an improper success receipt. Test digest mismatch, a conflict fixture that returns zero, missing CI proof and a squash-merged PR whose delivered checker differs. Exercise rendering, the template CLI and fanout with fake children. The inventory gate must reject omissions, duplicate assignments and a missing/empty source snapshot. It can carry a named blocked target until final reconciliation.

## Done when

The gate passes. Record the revision, commands and observed results. Preserve the evidence needed to resume.

## Resume notes

(none)

---
id: 07b-owner-pilot-change
status: done
depends_on: [07-prepare-rollout]
touches:
  - plans/run-reliability/fleet/render.py
  - plans/run-reliability/fleet/check_rollout.py
  - plans/run-reliability/fleet/rolloutlib.py
  - plans/run-reliability/fleet/test_rollout.py
  - plans/run-reliability/fleet/README.md
  - plans/run-reliability/records/preflight-baseline.md
lane: none
gate: python3 plans/run-reliability/fleet/test_rollout.py && python3 plans/run-reliability/fleet/check_rollout.py inventory && python3 scripts/check_context.py
claimed_by: claude cli-default
claimed_at: "2026-12-09T13:24:36Z"
evidence: gate passed 2026-12-09 (driver-verified)
---

# Apply owner decisions: an active-plan target and a larger pilot

## Change

This is a repair step. The orchestrator added it on 2026-12-09 after an owner decision.

The pilot wave already ran. Its two targets passed `fanout.py verify`. The owner then decided two things about one more repository:

1. Adopt the checker in it now, although it has an active plan. That plan has not started. The pinned checker passes it with 0 errors.
2. Make it a pilot target. Keep the two pilot targets that already ran and verified. The pilot has three targets.

The rollout tools cannot do this now. `render.py` classifies a repository with an active plan as `outstanding` (busy). `set_aside` refuses a pilot wave that has fanout state. The inventory gate expects a pilot of two.

**The decision record.** The operator writes it outside Git, at `$RALPH_WORK/ralph-looper/run-reliability/operator/owner-decisions.json`. The file exists now. Do not change it. Format:

```json
{"schema": 1, "decisions": [
  {"repo_id": 1, "name": "<repo>", "kind": "adopt-with-active-plan", "plans": ["<plan>"],
   "reason": "<text>", "decided_by": "owner", "date": "YYYY-MM-DD"},
  {"repo_id": 1, "name": "<repo>", "kind": "add-to-pilot", "reason": "<text>",
   "decided_by": "owner", "date": "YYYY-MM-DD"}
]}
```

**Required behavior.**

- `reconcile` reads the decision record when it exists. A missing file means no decisions. A malformed file, an unknown `kind`, or a `repo_id` that is not in the snapshot is an error.
- `adopt-with-active-plan`: a target whose active plans are all named in the decision is `adopt`, not busy. The row keeps `active_plans` and records the decision. An active plan that the decision does not name still makes the target busy. The other rules (archived, dirty checkout, divergent checker, behind) still apply.
- `add-to-pilot`: add a command, for example `render.py render pilot --add <name>`. It appends the target to the existing pilot wave. It must not change or remove the rows that already ran. It refuses a target that is not `adopt`, or a target that is already in a wave. It records the new wave digest, keeps the old wave file and digest in the history, and names the decision. Fanout must see the new row as a target to provision. Check this with `lib/fanout.py ready` on a scratch bundle.
- The `inventory` gate and the `wave pilot` gate accept a pilot of three when an `add-to-pilot` decision authorizes the third target. Without a decision, keep the old rule (two targets, or each ready target if fewer). An added target that is not in the decision record fails the gate.
- Keep the source pin, the denominator and the private-name rules. Put only counts in tracked files.

Add tests to `test_rollout.py` with disposable remotes: a decision that allows an active plan; an active plan that the decision does not name; a malformed record; a decision for an unknown repository; adding a target to a pilot that has fanout state; refusing an added target that is busy or already assigned; and a gate failure for a third pilot target without a decision.

**Operator actions after this step (not for the worker).** The operator runs `render.py reconcile --operator --refreeze`, then the add command, then runs the pilot wave again. Fanout reuses the two verified children. Do not run fanout `provision` or `run` yourself. Do not change the real runtime bundle. Use scratch copies in tests.

Update the counts in `records/preflight-baseline.md` only if your test of the real inventory (read-only) shows them. Describe the decision there in general words, without the repository name.

## Done when

The gate passes and the step records the commands, results and revision. Keep the gate and scope from the plan branch.

## Resume notes

(none)

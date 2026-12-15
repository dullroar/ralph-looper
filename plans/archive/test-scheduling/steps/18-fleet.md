---
id: 18-fleet
status: done
depends_on: [17-owner-go, 18a-pytest-ids]
touches:
  - plans/archive/test-scheduling/records/fleet.tsv
lane: none
agent: operator
gate: python3 scripts/check_records.py plans/archive/test-scheduling/records/fleet.tsv --min-rows 1 --columns wave,targets,verified,published,outstanding,verified_on --match 'targets=[0-9]+' --match 'verified=[0-9]+' --match 'published=[0-9]+' --match 'outstanding=[0-9]+' --match 'verified_on=[0-9]{4}-[0-9]{2}-[0-9]{2}'
claimed_by: operator
claimed_at: "2026-12-15T17:55:43Z"
evidence: gate passed 2026-12-15 (operator step, driver-verified)
---

# Run and publish the remaining children in bounded waves

## Change

Operator step. Refresh the owner inventory. Render the waves with `fleet/render.py`. Run each wave with the runner of step 11. Start with two children at a time and one worker for each child. Raise the limits only from the measured load of the pilot. An exclusive check of one child waits for the exclusive check of another: this is correct.

Do not start a child in a target where a plan runs. Do not start a child in a deferred or exempt target. Let the other children finish when one child fails.

Verify each wave with `fanout.py verify`. Publish each child through the review process of its repository, after hosted CI passes on the exact head. Write one row for each wave in `records/fleet.tsv`: the name of the wave and the counts of targets, verified children, published children and outstanding children. Keep the target names in the runtime records. Commit the record on the plan branch.

## Done when

The gate passes. An outstanding child stays visible in the record and in step 19.

## Resume notes

(none)

## Operator record (2026-12-15)

- Owner inventory and audit facts in the runtime directory; `fleet/render.py --threshold 60 --wave-size 2` gave 13 waves of 2 (26 targets), 3 deferred and 3 exempt rows. Waves ran with the runner of step 11 plus step 18a; up to four children at a time after the first waves showed light load.
- Each child was published after `fanout.py verify`, hosted CI on the exact head and a merged tree equal to the verified tree; one receipt for each target is in `operator/receipts/` of the runtime directory. The owner gave a standing approval for publication under those conditions.
- Seed repairs during the fleet, each committed on this branch and applied to running children with `fanout.py amend`: context scripts that a target lacks (9 targets), spec and step requirements for strict plan checkers (13), a split unittest report (buffered runner report), pytest suites (step 18a, `pytest-verbose`), `docker` not on the worker allowlist, two pytest calls or a runner without per-test lines (`ids: none` with a reason), and book toolchains that only hosted CI or a publishing host has (`ci_only`, or a recorded `not-in-full`).
- One target's default branch received a bot commit after provisioning; it was brought in with `fanout.py followup` and verified again.
- One worker left a lab supervisor and container running after a manual full check; the operator stopped them. A worker that runs a check by hand must not leave detached processes.
- One hosted macOS job was cancelled while queued; the operator reran that job before publication.

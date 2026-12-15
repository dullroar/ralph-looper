---
id: 18-fleet
status: pending
depends_on: [17-owner-go, 18a-pytest-ids]
touches:
  - plans/test-scheduling/records/fleet.tsv
lane: none
agent: operator
gate: python3 scripts/check_records.py plans/test-scheduling/records/fleet.tsv --min-rows 1 --columns wave,targets,verified,published,outstanding,verified_on --match 'targets=[0-9]+' --match 'verified=[0-9]+' --match 'published=[0-9]+' --match 'outstanding=[0-9]+' --match 'verified_on=[0-9]{4}-[0-9]{2}-[0-9]{2}'
claimed_by: ""
claimed_at: ""
evidence: ""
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

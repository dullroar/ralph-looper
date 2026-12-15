---
id: 15-pilot-run
status: done
depends_on: [14-pilot-seed, 14b-pilot-tools-repair, 14c-pilot-exclusive-probe]
touches:
  - plans/archive/test-scheduling/records/pilot.tsv
lane: none
agent: operator
gate: python3 scripts/check_records.py plans/archive/test-scheduling/records/pilot.tsv --min-rows 1 --columns repo,revision,pr,full_runs_before,full_runs_after,median_seconds_before,median_seconds_after,ids_equal,faults_caught,lock_overlaps,verified_on --match 'revision=[0-9a-f]{40}' --match 'pr=https://github\.com/dullroar/[A-Za-z0-9_.-]+/pull/[0-9]+' --match 'full_runs_before=[0-9]+' --match 'full_runs_after=[0-9]+' --match 'median_seconds_before=[0-9.]+' --match 'median_seconds_after=[0-9.]+' --require ids_equal=yes --require faults_caught=2 --require lock_overlaps=0 --match 'verified_on=[0-9]{4}-[0-9]{2}-[0-9]{2}'
claimed_by: operator
claimed_at: "2026-12-15T15:10:52Z"
evidence: gate passed 2026-12-15 (operator step, driver-verified)
---

# Run and publish the pilot child

## Change

Operator step. Run the wave `pilot` with the runner of step 11, one worker for the child. Use the commands of the [rollout](../rollout.md). Review the child diff and its records. Publish the child through the review process of the pilot target, after hosted CI passes on the exact head.

Write one row in `records/pilot.tsv` from the child records: the counts of full-suite runs and the median wall times of both arms, if the acceptance test IDs equal the audit, the number of injected faults that were caught at the planned point, the number of lock overlaps, the commit on the fetched default branch, the pull request and the date. Commit the record on the plan branch.

The gate requires equal IDs, both faults caught and no overlap. It does not require a gain. If the new schedule is not faster, write the true numbers. Step 16 and the owner decide what follows.

## Done when

The gate passes.

## Resume notes

(none)

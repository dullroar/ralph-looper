---
id: 14-pilot-seed
status: done
depends_on: [13-template-run]
touches:
  - plans/archive/test-scheduling/seeds/pilot
  - plans/archive/test-scheduling/pilot
  - plans/archive/test-scheduling/waves/pilot.tsv
  - tests/test_pilot_tools.py
lane: none
gate: python3 tests/test_pilot_tools.py && test -s plans/archive/test-scheduling/seeds/pilot/plan.md && test -s plans/archive/test-scheduling/waves/pilot.tsv && python3 scripts/check_context.py
claimed_by: claude claude-sonnet-5-5
claimed_at: "2026-12-15T03:56:05Z"
evidence: gate passed 2026-12-15 (driver-verified)
---

# Write the pilot child and its paired measurement

## Change

Write the seed of the pilot child in `seeds/pilot/` and the wave manifest `waves/pilot.tsv` for the pilot target of the [rollout](../rollout.md). The child has the five steps of the table "The pilot".

Write the tools in `pilot/`, with the Python standard library only:

- `audit.py`: record the base commit, the Python version, the CI commands, the duration of three full runs and their test IDs. Fail if the three ID lists differ, or if `lib/suite_ids.py collect` refuses a report because it does not match the summary of the suite. If the pilot's report is split by logs, record that, and make the Declare step of the child write the runner report to its own stream with the same discovery and exit status.
- `measure.py`: run the fixture plan in scratch clones with a fake agent, three repeats for each arm: the full command in each gate, and the new schedule. Record the count of runs of each level, the wall time of each repeat and the median. The fixture plan has six script steps that change real files of the target in a reversible way. One step changes a shared fixture.
- `probe.py`: inject the two faults of criterion 4 in a scratch clone and start two exclusive checks at the same time. Record where each fault was caught and the lock waits.
- Each tool writes a TSV or Markdown record that the child gate reads. No tool writes outside the scratch directory and the record file. No tool needs a credential.

Test the tools in `tests/test_pilot_tools.py` against a scratch target that has a small suite. Include a failing audit (unequal IDs) and a measurement where the new schedule is not faster: the record must say so and the tool must not hide it.

## Do not change

The pilot target itself: this step writes only in the parent. The gate.

## Done when

The gate passes. Record the revision, the commands, the results and each skipped check in this file.

## Resume notes

(none)

---
gist: "Read me when: you run the fleet of the test-scheduling plan and need the owner decision about it."
---

# Owner decision about the fleet

```text
approved-on: 2026-12-15
fleet: go
threshold-seconds: 60
no-hosted-tests: declare only
```

The owner read `records/pilot-lessons.md` and approved its three recommendations: start the fleet; 60 seconds between "short suite" and "long suite", in place of the start value of 120; a target without hosted tests declares `full` from its documented test command, records the number of tests that hosted CI does not run, and gets no CI job. For each target with a number above 0, the owner decides about a CI job with the number in hand.

Hosted CI on the exact head of the pilot pull request was read before the decision: the `check` and `controls` jobs passed on the head commit, and the pull request was merged.

The fleet runs two children at a time. Each child is published only after hosted CI passes on its exact head and the owner approves it.

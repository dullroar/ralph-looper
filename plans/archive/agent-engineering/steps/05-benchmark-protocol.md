---
id: 05-benchmark-protocol
status: done
depends_on: []
touches:
  - plans/agent-engineering/benchmark.md
lane: none
gate: test -s plans/agent-engineering/benchmark.md && python3 scripts/check_context.py
claimed_by: codex gpt-6.1-terra
claimed_at: "2026-12-12T15:58:26Z"
evidence: gate passed 2026-12-12 (driver-verified)
---

# Specify a repeatable instruction experiment

Write a protocol a separate benchmark project can run. Define a small fixed task set with expected behavior, held-out checks and tested mutations. Include implementation, review, context retrieval and restart cases. Freeze starting commits, model and harness versions, effort or equivalent limits, tool permissions, and verification. Use isolated repeated runs and balance order to reduce timing bias.

Compare a bare agent, pinned Ponytail, the current repository rules, rules plus the new implementation order, rules plus indexed context, and full Ralph. State exactly what varies in each arm. Compare prompts under the same harness where possible. Report the full Ralph arm separately where it changes execution or permit sets. A second model tier is a replication, with its own results.

Define cost per verified completion, hidden correctness, mutation detection and survival, first-attempt gates, regressions, changes outside scope, code and dependency growth, context tokens, elapsed time, human interventions and interrupted-run recovery. Publish numerator, denominator, repeats, failed or unknown runs, and uncertainty. Report mutation detection across all cases as well as among cases with tests. Missing cost stays unknown. Treat code size as descriptive. Predeclare what would justify adoption, revision or rollback with correctness and control outcomes protected first.

Give a sample result format and a dry-run checklist. State who must approve the live runs, tasks, data, model and cost. The parent can finish with the protocol. Paid experiments and comparative performance claims require a separate run.

## Evidence

- `test -s plans/agent-engineering/benchmark.md && python3 scripts/check_context.py`: passed.
- The protocol specifies an offline dry run for a separate project. No live benchmark, model, API, or network call was run.
- Review clarification: six repeats use a complete balanced Latin square. Fixed clean and changed controls make mutation challenges comparable and retain unavailable challenges in the denominator. The same gate passed after the clarification.

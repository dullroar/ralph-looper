---
gist: "Read me when: you change test coverage, shared fixtures, CI groups or merge evidence."
---

# Test and CI efficiency

These practices apply to this repository as of December 2026.

- Measure before changing test work. Keep the baseline, conditions and
  limits. Compare like runs. Local timing does not prove hosted CI speed.
- Keep full coverage. Map each retired assertion to a named retained test.
  Preserve checks that cover different layers or adapters, even when they
  exercise the same path. The runbook review replay owns the retired defect
  amendment and recovery assertions. Bash and PowerShell remain distinct.
- Build immutable setup once when it can be reused safely. Give each test or
  scenario a scoped mutable copy. Do not share mutations or cache a pass.
  The runbook builds a scratch runner once per test class and isolates its
  replay paths. A test must still run the real gate and check its own result.
- Discover every `tests/test_*.py` file exactly once across runner groups.
  The default group owns new files. Missing required files, duplicate
  assignments, empty groups and empty unittest files fail. Run
  `python3 tests/test_runner_inventory.py` to check the inventory and routing.
- Run `python3 scripts/run_runner_tests.py long-run`, `resume` and `default`,
  plus `bash tests/run.sh`, `bash tests/run-pwsh.sh`, and the PowerShell review
  replay named in the workflow. PowerShell is required for full evidence.
- Keep the distinct controls, plan preflight and runner producers. The
  `runner-tests` aggregate requires explicit success from each producer.
  The merge helper requires the current PR head, current base ancestry and
  successful current workflow evidence. Missing, stale, malformed, skipped
  or failed evidence must block the merge. Never reuse a cached pass for a
  different candidate.

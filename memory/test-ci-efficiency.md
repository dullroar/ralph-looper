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
- Keep a step gate focused: it proves the change of its step. Put a broader
  suite where `test-levels.toml` says: an owed level before the merge for a
  sensitive path, a regression checkpoint between batches, and the full level
  as acceptance of the plan head. Hosted CI stays the release gate. Do not
  lower a level to save time. See `docs/planning.md` and `docs/test-levels.md`.
- A pass is bound to its tree, command and declaration (`evidence.jsonl`).
  A skipped, timed-out, missing or stale result is not a pass. A timed suite
  is `exclusive`: it never runs in a parallel gate.
- A worker runs the tests of its step and the gate one time. The driver runs the
  broader levels. As of 2026-12-14, recorded runs show: 92% of steps merge at
  the first attempt; a retry after `blocked` or `partial` merged 0 of 18 times;
  95% of merged attempts took under 24 minutes; plans with broad gates spent
  24% to 41% of their time in checks after the worker.
- What the pilot and the fleet taught, as of 2026-12-15:
  - Pilot (`vips_mcp`): full-suite runs fell 50.0% (6 to 3) and median wall
    time fell 47.4%, with equal test IDs. The reduction has no margin. One
    target and a fake agent give a mechanism proof, not a fleet-wide gain.
  - Set the split threshold at a 60 second full suite. Below it, declare
    only. A target with no hosted tests records the number of tests that
    hosted CI does not run (`gap-tests`).
  - A report that logs split in two streams loses test IDs. Print the report
    to its own stream. A `ci_only` command goes in `ci_only` and never in
    `commands`. Commit the index entry of a plan before the audit.
  - Fleet: 37 repositories, 21 adopted, 7 declaration only, 3 deferred,
    3 exempt, 2 excluded, 1 outstanding (this repository, until publication).
  - Tokens: no controlled before and after number exists (G2). Do not
    claim a token saving.
  - A hosted CI time of the new tests was not read in the step `20-verify`
    run. Read it from the pull request head before you claim a CI gain.
- Keep the distinct controls, plan preflight and runner producers. The
  `runner-tests` aggregate requires explicit success from each producer.
  The merge helper requires the current PR head, current base ancestry and
  successful current workflow evidence. Missing, stale, malformed, skipped
  or failed evidence must block the merge. Never reuse a cached pass for a
  different candidate.

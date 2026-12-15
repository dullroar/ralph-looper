---
id: p05-verify
status: pending
depends_on: [p03-measure, p04-probe]
touches:
  - plans/test-levels/records/verify.md
  - plans/test-levels/steps/p05-verify.md
lane: none
requirements: [R5]
gate: test -s plans/test-levels/records/verify.md && grep -q '^verdict: fresh$' plans/test-levels/records/verify.md && grep -Eq '^runner-commit: [0-9a-f]{40}$' plans/test-levels/records/verify.md && grep -Eq '^verified-head: [0-9a-f]{40}$' plans/test-levels/records/verify.md && python3 tests/test_levels_parity.py && python3 scripts/build_indexes.py --check && python3 scripts/plan_preflight.py plans/test-levels && python3 scripts/check_context.py && git diff --check
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Check the child head in a fresh clone with the new runner

## Change

Write `plans/test-levels/records/verify.md`. It starts with front matter that has a `gist` key ("Read me when: you need the result of the full-level check of the pilot."). Then it has these lines, each alone, so that the gate can read them:

- `verified-head: <40-character commit>`: the head that you checked.
- `runner-commit: <40-character commit>`: the commit of the runner that you used.
- `verdict: fresh`: the verdict line of the evidence check, from the runner.

Do these things in order.

1. Find the runner as in `p01-audit`. Check that `lib/levels.py`, `lib/checkpoint.py` and `lib/evidence.py` exist there. Record `git -C <runner> rev-parse HEAD`.
2. Commit your work so far. Make a fresh clone: `git clone <this worktree> <scratch>/fresh`. The scratch directory is new and empty and is outside the repository. Record the commit of the clone as `verified-head`. It has the steps p01 to p04.
3. In the clone, run `python3 -I <runner>/lib/levels.py validate test-levels.toml`. It must print `levels: ok`.
4. Run the full level with the tested runner: `python3 -I <runner>/lib/checkpoint.py check <scratch>/fresh test-levels <scratch>/rt/fresh/test-levels <verified-head> --level full`. It ends with `CHECK PASSED`. If it fails, find the cause. Do not weaken a test.
5. Read the verdict: `python3 -I <runner>/lib/evidence.py status <scratch>/fresh test-levels <scratch>/rt/fresh/test-levels`. It must print `verdict fresh`.
6. Read the counts of the test IDs from `<scratch>/rt/fresh/test-levels/evidence.jsonl` (the `ids` object).
7. Write the record. Add the commands that you ran, the result of each, the time of the full level, the counts of the test IDs, each skipped test with its reason and the checks of the target that you ran. Say which checks you did not run (hosted CI on the exact head) and what risk remains. Use no personal path. Write `<scratch>` and `<runner>` as placeholders.

## Do not change

- Any file except the record and this step file. The gate.
- The runner checkout. Never write in it.

## Already done by earlier steps

- p01 to p04: the audit, the declaration, the measurement and the probe.

## Done when

- The gate passes. The verdict line is `verdict: fresh`.
- The existing checks of the target passed in the clone (they are in the full level).
- Record the revision, the commands, the results and each skipped check in "Resume notes".

## Record

Set `status: done`. Fill `evidence` with the gate command, the result and the date.
If you cannot finish, write "Resume notes" below. Keep the status `in_progress`.

Worker note (orchestrator): read `RALPH_RUNNER`, `REPOS_ROOT` and `RALPH_WORK` with `env` or `python3 -c "import os; print(os.environ.get('RALPH_RUNNER'))"`, then write the literal path into each later command. The agent allowlist refuses `printenv`, commands that expand a variable such as `$RALPH_RUNNER`, and `ls`, `mkdir` or `cd` on paths outside this worktree. `python3 <literal path>/plans/archive/test-scheduling/pilot/<tool>.py ...` is allowed, and the tools make their own scratch directories. A refused command is not a refused Bash: try the allowed form before you report `blocked`.

## Resume notes

(none)

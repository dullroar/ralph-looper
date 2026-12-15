---
id: l04-verify
status: pending
depends_on: [l03-rules]
touches:
  - plans/test-levels/records/verify.md
  - plans/test-levels/steps/l04-verify.md
lane: none
gate: test -s plans/test-levels/records/verify.md && grep -q '^verdict: fresh$' plans/test-levels/records/verify.md && grep -Eq '^runner-commit: [0-9a-f]{40}$' plans/test-levels/records/verify.md && grep -Eq '^verified-head: [0-9a-f]{40}$' plans/test-levels/records/verify.md && python3 -m unittest discover -s tests && python3 scripts/build_indexes.py --check && python3 scripts/check_context.py && git diff --check
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Check the plan head in a fresh repository with the runner

## Change

Write `plans/test-levels/records/verify.md`. It starts with front matter that has a `gist` key ("Read me when: you need the result of the full-level check of the test-levels plan."). Then it has these lines, each alone on a line, so that the gate can read them:

- `verified-head: <40-character commit>`: the head that you checked.
- `runner-commit: <40-character commit>`: the commit of the runner that you used.
- `verdict: fresh`: the verdict line of the evidence check, from the runner.

Do these things in order.

1. Find the runner. Use the directory in the variable `RALPH_RUNNER` if it is set. Else use `$REPOS_ROOT/ralph-looper`. Check that `lib/levels.py`, `lib/checkpoint.py` and `lib/evidence.py` exist there. Record `git -C <runner> rev-parse HEAD`. If the runner has no `lib/checkpoint.py`, set this step `blocked` and write the reason. Do not use another tool in its place.
2. Make a fresh repository: `git clone <this worktree> <scratch>/fresh`. The scratch directory is new and empty and is outside the repository (use `$RALPH_WORK`, or the temporary directory of the system). Record `git -C <scratch>/fresh rev-parse HEAD` as `verified-head`. This is the commit that has the steps l01 to l03.
3. In the clone, run `python3 -I <runner>/lib/levels.py validate test-levels.toml`. It must print `levels: ok`.
4. Run the full level with the tested runner: `python3 -I <runner>/lib/checkpoint.py check <scratch>/fresh test-levels <scratch>/rt/fresh/test-levels <verified-head> --level full`. It prints the time of each command and ends with `CHECK PASSED`. If it fails, find the cause. Do not weaken a test.
5. Read the verdict: `python3 -I <runner>/lib/evidence.py status <scratch>/fresh test-levels <scratch>/rt/fresh/test-levels`. It must print `verdict fresh`.
6. Read the counts of the test IDs from `<scratch>/rt/fresh/test-levels/evidence.jsonl` (the `ids` object: `passed`, `failed`, `skipped`, `duplicate`).
7. Write the record. Add the commands that you ran, the result of each, the time of the full level, the counts of the test IDs, and each skipped test with its reason. Say which checks you did not run (hosted CI, the PowerShell shell) and what risk remains. Use no personal path. Write `<scratch>` and `<runner>` as placeholders.

## Do not change

- Any file of the template except the record and this step file. The gate.
- The runner checkout. Never write in it.

## Already done by earlier steps

- l01 to l03: the declaration, the parity test, the plan templates and the rules.

## Done when

- The gate passes. The verdict line is `verdict: fresh`.
- The existing tests of the template passed in the fresh clone (they are in the full level).
- Record the revision, the commands, the results and each skipped check in "Resume notes".

## Record

Set `status: done`. Fill `evidence` with the gate command, the result and the date.
If you cannot finish, write "Resume notes" below. Keep the status `in_progress`.

## Resume notes

(none)

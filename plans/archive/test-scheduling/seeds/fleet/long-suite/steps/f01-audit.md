---
id: f01-audit
status: pending
depends_on: []
touches:
  - plans/test-levels/records/audit.md
  - plans/AGENTS.md
  - plans/test-levels/steps/f01-audit.md
lane: none
requirements: [R1]
gate: test -s plans/test-levels/records/audit.md && grep -Eq '^base-commit: [0-9a-f]{40}$' plans/test-levels/records/audit.md && grep -q '^ci-command: ' plans/test-levels/records/audit.md && grep -Eq '^run-3-seconds: [0-9.]+$' plans/test-levels/records/audit.md && (grep -q '^result: pass$' plans/test-levels/records/audit.md || grep -q '^report-split: yes$' plans/test-levels/records/audit.md) && (test ! -f scripts/build_indexes.py || python3 scripts/build_indexes.py --check) && python3 scripts/plan_preflight.py plans/test-levels && (test ! -f scripts/check_context.py || python3 scripts/check_context.py) && git diff --check
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Audit the base state and the test IDs

## Change

- Bash works. `docker` is not on the allowlist, so a direct `docker ...` call is refused; that refusal is for that command only. Run the suite as `bash scripts/test_docker.sh`, or through the audit tool with `python3 -I <runner>/...`. A refused command is not a refused Bash: try the next command.
- This repository may lack `scripts/build_indexes.py`, `scripts/check_context.py` or `plans/AGENTS.md`. Run a script only if it exists; the gate does the same. Create no `plans/AGENTS.md`. A `python3 -I` call with a literal path outside this worktree is allowed. To list or read files there, use the Glob and Read tools, not `ls` or `cat`.
- If `scripts/build_indexes.py` exists, run it first. It lists the plan `test-levels` in `plans/AGENTS.md`. Commit.
- Find the runner (see `plan.md`). Check that `plans/archive/test-scheduling/pilot/audit.py` and `lib/suite_ids.py` exist there. If not, set this step `blocked`.
- Find the command of the full suite: the one that the hosted workflow runs.
- Run the audit with the suite command of this repository. It makes three runs. Write the record in a scratch directory:
  `python3 -I <runner>/plans/archive/test-scheduling/pilot/audit.py --target . --suite-cmd "<the suite command>" --out <scratch>/audit.md --scratch <new empty directory>`
- Copy the record to `plans/test-levels/records/audit.md`. Add a section `## Notes` after the last line. List each test that hosted CI does not run, and each command that you could not run on the host. Write `none` if there is nothing.
- If the three ID lists differ (`ids-equal: no`, exit 1), do not run again to get a pass. Set this step `blocked` and write the `id-differs` lines in "Resume notes".
- If the tool reports `report-split: yes` (exit 2), run it once more with the buffered form of the same command, which prints the runner report after the suite: `python3 -c "import io,sys,unittest; s=io.StringIO(); r=unittest.TextTestRunner(stream=s,verbosity=2).run(unittest.defaultTestLoader.discover('<start dir>', pattern='<pattern>')); sys.stdout.write(s.getvalue()); sys.exit(not r.wasSuccessful())"`, with the environment prefix of the documented command. Keep the record of that run and name both commands in the notes. Do not drop a stream with `2>/dev/null`.
- pytest. If the suite runs pytest, pass `--ids pytest-verbose` to the audit tool. pytest prints test IDs only with `-v`. On the host, add `-v` to the documented command for the audit and name both commands in the notes. In a Docker script without `-v` (for example `pytest -q`), the audit reports `result: fail (ids not read)`; `f02-declare` adds `-v` and runs the audit again.

## Do not change

- Any file of the repository except the record, the index and this step file. The gate.
- The code of the repository or its tests.

## Already done by earlier steps

- None. This is the first step.

## Done when

- The gate passes.
- Record the revision, the command and the result in "Resume notes".

## Record

Set `status: done`. Fill `evidence` with the gate command, the result and the date.
If you cannot finish, write "Resume notes" below. Keep the status `in_progress`.

## Resume notes

(none)

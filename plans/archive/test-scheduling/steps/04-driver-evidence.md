---
id: 04-driver-evidence
status: done
depends_on: [03-evidence, 03b-early-stop]
touches:
  - ralph-looper
  - ralph-looper.ps1
  - lib/usage.py
  - lib/report.py
  - tests/test_driver_evidence.py
  - tests/test_report.py
  - tests/run.sh
  - tests/run-pwsh.sh
lane: none
gate: python3 tests/test_driver_evidence.py && python3 tests/test_report.py && bash tests/run.sh && command -v pwsh && bash tests/run-pwsh.sh && python3 scripts/check_context.py
claimed_by: claude claude-sonnet-5-5
claimed_at: "2026-12-14T23:50:48Z"
evidence: gate passed 2026-12-14 (driver-verified)
---

# Record each driver gate and report the evidence status

## Change

Change both drivers in one commit. Keep them equal in behavior.

- Before the driver gate, take the tree of the step worktree with `lib/evidence.py tree`. After the gate, write one evidence record of kind `gate` and level `focused`: commit, tree, the digest of the gate text, exit code, duration in milliseconds, timeout flag, batch peers, load average, platform and attempt identity.
- After the commit of the step, compare the checked tree with the committed tree. If more than the step file differs, write `exact: false` with the paths. Do not fail the attempt for this in this step. Report it in the result line.
- Write the step evidence as `gate passed <date> at tree <12 hex> (driver-verified)`. Find each reader of the old text in this repository first (`lib/fanout.py`, `lib/report.py`, the tests, the plan checks) and keep them correct.
- Add the gate duration to the gate line and the outcome line of the usage ledger. Old lines without the field stay valid. `lib/report.py` prints the gate time for each route when the field is there.
- Add the read-only mode `--evidence` (`-Evidence`). It prints the report of `lib/evidence.py status`. It starts no worker and runs no gate.
- Add the capability word `evidence-records`.

Test both driver entry points in scratch repositories with a fake agent: a pass, a failed gate, a gate timeout, a gate that changes a tracked file, a script step, an operator step and a restart after `kill -9`. Count the records. Remove inherited `AGENT_CMD_*` and `LOCAL_AGENT_CMD` variables before a test starts a driver.

## Do not change

The order of the driver checks: contract, gate, scope, secret guard, merge. The exit codes. The gate.

## Done when

The gate passes. Record the revision, the commands, the results and each skipped check in this file.

## Resume notes

Attempt 2. The work of this step is done in both drivers. One reader of the old evidence text is outside `touches`, so the step needs an amendment.

- Failing command: `python3 tests/test_fanout.py` (exit 1, 8 of 13 tests fail: `alpha: step 01-a has no driver evidence`)
- Working revision: `7be4828` (base; the work is uncommitted or in the step commit)
- Observed phase: implementation (not in the gate: the gate does not run `tests/test_fanout.py`)
- Saved work: `ralph-looper`, `ralph-looper.ps1`, `lib/usage.py`, `lib/report.py`, `tests/test_driver_evidence.py`, `tests/test_report.py`, `tests/run.sh`, `tests/run-pwsh.sh`
- Missing permission or path: `lib/fanout.py` is not in `touches`
- Next verification: `python3 tests/test_fanout.py` after the amendment

Amendment request (for the orchestrator, by the existing amendment process). Add `lib/fanout.py` to `touches`. Change line 59 of `lib/fanout.py` from
`EVIDENCE = re.compile(r"gate passed \d{4}-\d{2}-\d{2} \(driver-verified\)")` to
`EVIDENCE = re.compile(r"gate passed \d{4}-\d{2}-\d{2}(?: at tree [0-9a-f]{12})? \(driver-verified\)")`.
The new text is `gate passed <date> at tree <12 hex> (driver-verified)`. The old text must stay valid: child plans that an older runner finished have it. This is the only reader of the old text in `lib/`, `scripts/` and `tests/`. Optional: `docs/routing.md` line 32 names the operator text without the tree (`gate passed <date> (operator step, driver-verified)`). The operator text is now `gate passed <date> at tree <12 hex> (operator step, driver-verified)`. Until the amendment is merged, `tests/test_fanout.py` fails and `fanout.py verify` rejects children that a new runner finished. Merge the fix before any fan-out run.

What the step does (decisions):

- Record. `lib/usage.py --record-evidence` writes one record (kind `gate`, level `focused`) to `evidence.jsonl` in the work directory with `lib/evidence.py`. Fields: `tree` (before the gate), `commit`, `spec_commit`, `command_digest` (SHA-256 of the gate text), `result` (`pass`, `fail` or `timeout`), `commands` (exit, ms, timeout), `conditions` (peers, load1, exclusive false, platform), `route`, `attempt`, `attempt_id`, `exact` and, if not exact, `paths`.
- When. A failed gate writes the record at once. A passed gate writes it after the step commit, so `exact` can use the committed tree. A scope or secret-guard failure writes a pass record before the attempt fails. An operator gate writes a record each time it runs (a wait gives a `fail` record). A killed attempt writes none.
- Exact. `exact: false` if the tree changed while the gate ran, or if the committed tree differs from the checked tree in more than the step file. The attempt does not fail for this. The result line gets ` EVIDENCE NOT EXACT: <paths>`.
- Ledger. The gate line and the outcome line get `gate_ms`. `lib/report.py` adds `gate_seconds_total`, `gate_seconds_median` (first table) and `gate_runs_timed` (JSON). Old lines print `n/a`.
- `--evidence` (`-Evidence`) prints `lib/evidence.py status` for the plan worktree. Exit 1 if the verdict is not fresh. The PowerShell variable `$Evidence` was renamed `$EvidencePy` because it clashes with the new switch.
- `evidence-records` is a new capability word, last in the list.

Verification at this revision (all in this worktree; `pwsh` is 7.7.1):

- `python3 tests/test_driver_evidence.py --driver bash` and `--driver pwsh`: PASS (pass, failed gate, timeout, gate that changes a tracked file, script step, operator step, `kill -9` and restart, `--evidence`, capability; the record counts are checked).
- `python3 tests/test_report.py`: PASS.
- `bash tests/run.sh`: PASS. `bash tests/run-pwsh.sh`: PASS. `python3 scripts/check_context.py`: ok.
- Also run: `tests/test_evidence.py` PASS, `tests/test_runner_inventory.py` PASS, `tests/test_fanout.py` FAIL (see above).
- Skipped check: `command -v pwsh` of the gate was not run by hand (the shell builtin is not on my allowlist). `pwsh --version` printed 7.7.1. Remaining risk: none for the gate; the driver runs it. `tests/test_runbook.py` was not run.

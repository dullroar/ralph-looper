---
id: 05-orchestrator-guide
status: done
depends_on: [01-planner-guide, 03b-report, 04c-target-preflight]
touches:
  - docs/orchestration.md
  - docs/planning.md
  - docs/routing.md
  - docs/fanout.md
  - docs/README.md
  - README.md
  - AGENTS.md
  - lib/PROMPT.md
  - tests/test_runbook.py
lane: none
gate: python3 tests/test_runbook.py && python3 scripts/check_context.py && git diff --check
claimed_by: claude cli-default
claimed_at: "2026-12-09T02:37:50Z"
evidence: gate passed 2026-12-09 (driver-verified)
---

# Document the first failure, handoff and follow-up

## Change

Add a short planner and orchestrator entry point to the README, agent contract and docs index. Link the planner guide. Use `docs/orchestration.md` for the operator workflow. Keep the worker prompt short. Give it a structured Resume notes example with failing command, working revision, observed phase, saved work, missing permission or path, and the next verification action. The driver supplies verified status.

Provide a decision table for implementation failure, unchanged repeat, gate timeout, scope rejection, stale retained worktree, merge conflict, operator wait and usage limit. Include the appropriate log, command, responsible role, retry condition and stop condition. Give concrete commands for both shells where they differ. Prefer rechecking saved work to rerunning a worker. Include an unattended example that continues a disjoint step while another waits. Explain jobs as an upper bound, batch barriers, gate load and the cost and timeout settings. Include the difference between driver status and a read-only inspection.

Show a planner finding a missing generator source before launch and an orchestrator finding a real defect after launch. For the latter, save reproducing evidence, name the owner, append a narrow repair, add it as a dependency of final verification, validate the graph, resume and rerun the closing gate. Show a fresh-context handoff and an owner-only decision about a changed acceptance criterion. Record amendment reason and exact commit. Explain the different fanout rules for seed changes, follow-ups and publication. Document automatic target preflight on launch and amendment, its diagnostic and its legacy behavior. Link the fleet rollout for a missing or out-of-date checker. Retain operator-only actions.

Use `tests/test_runbook.py` to execute the guide’s copyable local examples or their checked-in sources from a temporary checkout. Assert expected selection, stale diagnosis, recovery, and a failed closing gate until the new repair lands. Keep one source of truth for example commands. Link the commands used, expected output and result from the step evidence.

## Done when

The gate passes and the step records the commands, results and revision. Keep the gate and scope from the plan branch.

## Resume notes

Nothing remains in this step. Work revision: `f1a7797`.

Commands and results:

| Command | Result |
| --- | --- |
| `python3 tests/test_runbook.py` | 5 tests OK |
| `python3 scripts/check_context.py` | all ok |
| `git diff --check` and `git diff --cached --check` | no output |
| `bash tests/run.sh` (extra, for the prompt change) | PASS |

The PowerShell suite was not run in this step. No driver code changed. The test checks only that the PowerShell options in the command table are driver parameters. It does not execute PowerShell examples.

The example commands and expected output have one source: [orchestration.md](../../../../docs/orchestration.md). [test_runbook.py](../../../../tests/test_runbook.py) runs them in a temporary checkout.

| Guide block | Expected result (observed) |
| --- | --- |
| `trace` | The generator reads the CSV source. |
| `setup` | Preview selects `01-api` and `02-web`. |
| `launch` | Exit 10. `04-close` fails its gate, attempt 1 of 3. |
| `evidence` to `early` | The closing gate fails on the plan head. Verdict `amended`. Early reconciliation is refused (exit 11). |
| `resume` | Exit 11. `03b-help` merges. `04-close` gets no new worker. |
| `reconcile`, `finish` | `04-close` passes with no worker (one launch in total). `ALL STEPS DONE`. |
| `wait-setup` to `wait-resume` | Exit 12 after the other steps finish, then exit 0 after the operator action. |

Findings for the orchestrator (outside `touches`, not changed):

- `.gitignore` has `out/`. So `plans/<plan>/out/registry.json` of `docs/examples/parallel-plan` is never committed: `03-verify` merges without its output. `docs/planning.md` now says this. To repair, rename the output folder of the example, or add an ignore exception.
- `--jobs 1` does not replace `jobs` from `loop.yaml` in `ralph-looper`. `-Jobs 1` does in `ralph-looper.ps1`. Also, only the Bash driver reads the limit variables from the environment. The guide documents both differences. `AGENTS.md` requires equal behavior.

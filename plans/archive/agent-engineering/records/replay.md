# Adoption and replay evidence

Source: repo-template revision `00d7c0921182509e9b17d184227c50b2ca451674`, PR #12. The published receipt is in [template.tsv](template.tsv).

Tested adoption revision: `dde584fae690820f74088c148d476bd3c792ab7a`.

After LF and trailing newline normalization, the rule block SHA-256 is `e40cbe7a2b5880f44d774c43cc818cb26b0caf8a95c70745ae9cea6ab0338889`. Both skill copies have SHA-256 `58949de89a01b7b3df30391c8b16fe19d0c892c2b697f8955656690a0f4d0c57`. All match the receipt.

## Clean replay

A clean scratch checkout at the tested revision ran these commands with PowerShell 7.6.6 on PATH and telemetry disabled:

```sh
RUNBOOK_DRIVER=bash python3 tests/test_runbook.py Runbook.test_review_repair_replay
RUNBOOK_DRIVER=pwsh python3 tests/test_runbook.py Runbook.test_review_repair_replay
```

Both exited 0. Each ran one test with the same assertions. The fake reviewer found the missing route. The operator decision accepted it. The normal driver ran the scoped repair and closing gate. A restarted controller rejected stale evidence and accepted a fresh review of the repaired candidate. The test also rejected incomplete reviewer inputs and a repeated finding without new evidence. No model or network call was used.

The review controller records and evaluates local JSON events. Inspection of `lib/review_cycle.py` found no process, Git, network or publication operation. The runbook assigns publication to the operator. The replay exercises the local review workflow, not an actual publication. The driver suite separately tests its pusher against a temporary local bare repository.

## Controls and limits

The complete gate from step 07 ran in the assigned worktree, with PowerShell 7.6.6 on PATH and `POWERSHELL_TELEMETRY_OPTOUT=1`. It exited 0:

```sh
cmp .agents/skills/review/SKILL.md .claude/skills/review/SKILL.md && grep -Fq 'Some ideas here were taken from [Ponytail](https://github.com/DietrichGebert/ponytail) with great gratitude.' README.md && test -s plans/agent-engineering/records/replay.md && python3 scripts/check_context.py && python3 scripts/plan_preflight.py --all && python3 tests/test_review_cycle.py && python3 tests/test_runbook.py && python3 tests/test_resume_amendment.py && bash tests/run.sh && command -v pwsh && bash tests/run-pwsh.sh
```

The context and preflight checks passed. The Python suites passed 14 review-cycle, 6 runbook and 48 retained-step tests. The no-review Bash and PowerShell driver suites passed. The driver suites exercise a failed gate, a changed gate, an out-of-scope change and a synthetic secret. The scope and secret cases assert that no candidate is merged. Step 04 records the fixed mutations: changed candidate, missing decision and skipped repair gate block the handoff; changed retained-step gate or scope blocks redispatch. Its clean controls restore a ready or resumable state.

The exact-head status check rejects stale review evidence. The controller checks the recorded evidence and revision; it does not independently verify the truth of a review packet. The operator must compare it with the current head before publication.

Live model calls, a paid pilot, benchmark runs, and actual fresh-reviewer host lifecycle exercises were deferred. Windows itself was not exercised; PowerShell ran on Linux. These are not covered by the offline replay.

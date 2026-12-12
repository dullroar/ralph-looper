---
id: 07-adoption
status: done
depends_on: [04-control-probes, 05-benchmark-protocol, 06-template]
touches:
  - AGENTS.md
  - README.md
  - .agents/skills/review/SKILL.md
  - .claude/skills/review/SKILL.md
  - plans/agent-engineering/records/replay.md
lane: none
gate: cmp .agents/skills/review/SKILL.md .claude/skills/review/SKILL.md && grep -Fq 'Some ideas here were taken from [Ponytail](https://github.com/DietrichGebert/ponytail) with great gratitude.' README.md && test -s plans/agent-engineering/records/replay.md && python3 scripts/check_context.py && python3 scripts/plan_preflight.py --all && python3 tests/test_review_cycle.py && python3 tests/test_runbook.py && python3 tests/test_resume_amendment.py && bash tests/run.sh && command -v pwsh && bash tests/run-pwsh.sh
claimed_by: codex gpt-6.1-terra
claimed_at: "2026-12-12T16:25:34Z"
evidence: gate passed 2026-12-12 (driver-verified)
---

# Adopt the shared guidance and verify the full workflow

Use the source revision in `records/template.tsv`. Copy the rule block to the standing rules in `AGENTS.md` and the canonical review skill to both host paths. Compare the copied rule block and skill to the receipt hashes. Add this sentence in an acknowledgement in `README.md`.

> Some ideas here were taken from [Ponytail](https://github.com/DietrichGebert/ponytail) with great gratitude.

Run the documented review cycle in a clean scratch checkout, including the stop and resume case. Compare the outcome in Bash and PowerShell with the same inputs. Verify the normal no-review path through both driver suites. Verify that a failed scope check, protected gate or secret check still blocks a merge. Confirm the review workflow has no publication side effect and that the operator’s merge decision uses current-head evidence. Use fake workers and no publication credentials in the replay.

Record source and tested revisions, hash comparisons, commands, exit results, mutations caught and any check or host not exercised in `records/replay.md`. A missing required gate, stale published receipt or missing PowerShell leaves the step open. Record any deferred live pilot or benchmark in the handoff.

## Evidence

- Adopted template revision `00d7c0921182509e9b17d184227c50b2ca451674`; normalized rule and both skill hashes match the published receipt.
- Tested adoption revision `dde584fae690820f74088c148d476bd3c792ab7a`. The clean scratch replay exited 0 for both Bash and PowerShell with the same assertions.
- The complete step gate exited 0, including both driver suites with PowerShell 7.6.6. See [replay evidence](../records/replay.md) for commands, controls and limits.
- Live pilot, benchmark, actual reviewer-host lifecycle and Windows remain untested.

---
id: 01-guidance
status: pending
depends_on: []
touches:
  - AGENTS.md
  - README.md
  - .agents/skills/review/SKILL.md
  - .claude/skills/review/SKILL.md
lane: none
gate: cmp .agents/skills/review/SKILL.md .claude/skills/review/SKILL.md && grep -Fq 'Some ideas here were taken from [Ponytail](https://github.com/DietrichGebert/ponytail) with great gratitude.' README.md && python3 scripts/check_context.py
---

# Write a shared coding rule and a read-only review skill

Add a short block in or next to the standing rules in `AGENTS.md`. Mark its bounds with `<!-- BEGIN SHARED IMPLEMENTATION RULE -->` and `<!-- END SHARED IMPLEMENTATION RULE -->`. The block tells planners and workers to confirm the need, trace callers and data, and choose in this order. Use existing repository code, standard library or platform features, installed dependencies, then a small complete implementation. Justify a new dependency, abstraction or option with a current requirement. Prefer removing obsolete code when the contract permits it. Preserve security, accessibility, validation, error handling, correctness and effective tests.

Write the `/review` skill at `.agents/skills/review/SKILL.md` and copy it to `.claude/skills/review/SKILL.md`. Cover local changes, a commit, a branch range, a completed plan and an existing PR. Name the base and head or the exact local diff scope, including staged, unstaged and relevant untracked paths. For a plan, check acceptance, evidence and relevant callers. For a PR, accept a read-only snapshot with its refs from the operator. If host threads are in scope, report incomplete collection. A session starts from repository rules, the task and the supplied evidence. It has read-only repository access and no publication credentials.

Trace callers, callees and data paths. Verify claims about dead code and expected load. Each material finding gives severity, requirement or invariant, file and line, a reproducible failure or concrete counterexample, impact, smallest fix and verification. Separate optional improvements and the conditions that would justify them. Give the tested scope, skipped checks, reason and residual risk. Say when no material finding was found and give the coverage. Carry prior decisions forward and reopen a decided finding only with new evidence. The reviewer does not edit files, requirements or PRs.

Add this sentence in an acknowledgement in `README.md`.

> Some ideas here were taken from [Ponytail](https://github.com/DietrichGebert/ponytail) with great gratitude.

Record the gate result and the local inputs used to walk through each supported review target. Use Resume notes for any untested target.

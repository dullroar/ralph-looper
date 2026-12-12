---
id: 06-template
status: done
depends_on: []
touches:
  - plans/agent-engineering/records/template.tsv
lane: none
agent: operator
gate: python3 scripts/check_records.py plans/agent-engineering/records/template.tsv --min-rows 1 --columns repo,revision,pr,rules_sha256,skill_sha256,verified_on --require repo=dullroar/repo-template --match 'revision=[0-9a-f]{40}' --match 'pr=https://github\.com/dullroar/repo-template/pull/[0-9]+' --match 'rules_sha256=[0-9a-f]{64}' --match 'skill_sha256=[0-9a-f]{64}' --match 'verified_on=[0-9]{4}-[0-9]{2}-[0-9]{2}'
claimed_by: operator
claimed_at: "2026-12-12T16:00:58Z"
evidence: gate passed 2026-12-12 (operator step, driver-verified)
---

# Verify the published template child

The operator copies the [seed](../seeds/repo-template/plan.md) into `plans/agent-engineering` on a branch in `repo-template`. The reference revision is `11adb408ed5b43cc79aca476c6a4cdb1eac663c9`. Fetch the current default branch before the child starts. Compare its rules, skill layout, script CI and scanner assumptions with the seed. Apply the normal amendment process if the current contract differs. Run the child on its own plan branch and publish with the authorization for that repository.

Fetch the template’s published default branch after the child PR merges. Check the expected files there, including the README credit. Repeat the child’s verification in a fresh repository made from that revision. Confirm the skill copies match, the shortcut cases work and the context checks pass. Inspect the PR’s actual merged revision and tests. The local gate checks receipt shape. The operator’s fresh-checkout check supplies the publication evidence.

Write one TSV row using the gate’s column order. Use the complete verified commit ID, PR URL and date. Compute `rules_sha256` from the exact shared Markdown inside the child’s rule markers, with LF line endings and a trailing newline. Compute `skill_sha256` from the canonical skill with the same newline convention. The closing step will check these hashes after copying the files. Keep raw logs outside Git. Record the commands and results in the step file and resume the parent.

## Operator evidence

- `git fetch origin main` and `git rev-parse refs/remotes/origin/main` confirmed the seed base `11adb408ed5b43cc79aca476c6a4cdb1eac663c9`. A comparison of the rules, skill layout, scripts and context workflow found no drift. The reviewed seed commit was `98443786b521fac5515cdbfd97d45186837667ae`.
- The stable Ralph runner passed both child step gates on the child plan branch. The archived PR head `4d7faa30300732e3c940b9565dd5e564564cf5b3` passed the GitHub `context` check. The merged tree equals the tested PR tree.
- After the merge of [repo-template PR 12](https://github.com/dullroar/repo-template/pull/12), `git fetch origin main` resolved the published default branch to `00d7c0921182509e9b17d184227c50b2ca451674`. The GitHub `context` check for this revision also passed.
- A new local Git repository imported with `git archive` from the published revision had the same tree hash. `python3 scripts/check_context.py`, `python3 scripts/build_indexes.py --check`, `python3 scripts/plan_preflight.py --all`, `python3 scripts/secret_guard.py --tracked`, and `python3 tests/test_list_shortcuts.py` exited 0. The five scanner tests passed. A plain copy had no markers. The scanner accepted a valid marker and returned exit 1 with the expected file and line when the revisit condition was removed.
- `cmp .agents/skills/review/SKILL.md .claude/skills/review/SKILL.md` passed. The README contains the requested credit. A Python SHA-256 check hashed the bytes between the rule markers and the canonical skill from `git show`, with LF and a trailing newline. The receipt records both hashes. The step's receipt command exited 0.
- The skill walkthroughs covered input and scope. The parent replay uses fake reviewers and does not establish live reviewer behavior.

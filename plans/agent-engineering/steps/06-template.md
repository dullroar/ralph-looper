---
id: 06-template
status: pending
depends_on: []
touches:
  - plans/agent-engineering/records/template.tsv
lane: none
agent: operator
gate: python3 scripts/check_records.py plans/agent-engineering/records/template.tsv --min-rows 1 --columns repo,revision,pr,rules_sha256,skill_sha256,verified_on --require repo=dullroar/repo-template --match 'revision=[0-9a-f]{40}' --match 'pr=https://github\.com/dullroar/repo-template/pull/[0-9]+' --match 'rules_sha256=[0-9a-f]{64}' --match 'skill_sha256=[0-9a-f]{64}' --match 'verified_on=[0-9]{4}-[0-9]{2}-[0-9]{2}'
---

# Verify the published template child

The operator copies the [seed](../seeds/repo-template/plan.md) into `plans/agent-engineering` on a branch in `repo-template`. The reference revision is `11adb408ed5b43cc79aca476c6a4cdb1eac663c9`. Fetch the current default branch before the child starts. Compare its rules, skill layout, script CI and scanner assumptions with the seed. Apply the normal amendment process if the current contract differs. Run the child on its own plan branch and publish with the authorization for that repository.

Fetch the template’s published default branch after the child PR merges. Check the expected files there, including the README credit. Repeat the child’s verification in a fresh repository made from that revision. Confirm the skill copies match, the shortcut cases work and the context checks pass. Inspect the PR’s actual merged revision and tests. The local gate checks receipt shape. The operator’s fresh-checkout check supplies the publication evidence.

Write one TSV row using the gate’s column order. Use the complete verified commit ID, PR URL and date. Compute `rules_sha256` from the exact shared Markdown inside the child’s rule markers, with LF line endings and a trailing newline. Compute `skill_sha256` from the canonical skill with the same newline convention. The closing step will check these hashes after copying the files. Keep raw logs outside Git. Record the commands and results in the step file and resume the parent.

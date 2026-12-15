---
id: 13-template-run
status: done
depends_on: [12-template-seed]
touches:
  - plans/archive/test-scheduling/records/template.tsv
lane: none
agent: operator
gate: python3 scripts/check_records.py plans/archive/test-scheduling/records/template.tsv --min-rows 1 --columns repo,revision,pr,declaration_sha256,accepted_tree,verified_on --require repo=dullroar/repo-template --match 'revision=[0-9a-f]{40}' --match 'pr=https://github\.com/dullroar/repo-template/pull/[0-9]+' --match 'declaration_sha256=[0-9a-f]{64}' --match 'accepted_tree=[0-9a-f]{40}' --match 'verified_on=[0-9]{4}-[0-9]{2}-[0-9]{2}'
claimed_by: operator
claimed_at: "2026-12-15T03:43:24Z"
evidence: gate passed 2026-12-15 (operator step, driver-verified)
---

# Run and publish the template child

## Change

Operator step. Run the wave `template` with the runner of step 11. Use the commands of the [rollout](../rollout.md) and of the fan-out guide. Review the child diff. Publish the child through the review process of `repo-template`, after hosted CI passes on the exact head.

Write one row in `records/template.tsv`: the repository, the commit on the fetched default branch, the pull request, the SHA-256 of the published `test-levels.toml`, the tree of the fresh acceptance record and the date. Commit the record on the plan branch.

## Done when

The gate passes.

## Resume notes

(none)

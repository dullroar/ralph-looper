---
id: 10a-routed-docs-variant
status: done
depends_on: [09-pilot-lessons]
touches:
  - plans/run-reliability/fleet/child.py
  - plans/run-reliability/fleet/render.py
  - plans/run-reliability/fleet/rolloutlib.py
  - plans/run-reliability/fleet/test_rollout.py
  - plans/run-reliability/fleet/seed
  - plans/run-reliability/fleet/README.md
  - plans/run-reliability/records/pilot-lessons.md
lane: none
gate: python3 plans/run-reliability/fleet/test_rollout.py && python3 scripts/check_context.py
claimed_by: claude cli-default
claimed_at: "2026-12-09T15:25:22Z"
evidence: gate passed 2026-12-09 (driver-verified)
---

# Support targets with the routed-docs context layout

## Change

This is a repair step. The orchestrator added it on 2026-12-09 during step 10.

Five fleet children stopped as `blocked` at `03-integrate` after three attempts each. In these targets `03-integrate` is a script step (`child.py integrate`), because they have no CI workflow. The gate `python3 scripts/check_context.py` failed with:

```
ERROR .../docs/plan-preflight.md: missing gist front matter
FAIL build_context_indexes.py
```

These targets use an older context layout. They have `scripts/build_context_indexes.py`. Every routed Markdown file must have front matter with `gist: "Read when: ..."`, and the docs index (`docs/README.md`, between the generated markers) is built by that script. The child wrote `docs/plan-preflight.md` with no front matter, and it did not rebuild the index. A script step gives the same result on each attempt, so the two retries could not help.

Read `scripts/build_context_indexes.py` in a real target of this layout (for example the clone `llmrc` under `REPOS_ROOT`; do not change it). Learn which folders it routes, the exact front matter it needs, the index files it writes, and its write and check options.

1. In `rolloutlib.py` (audit facts) detect this layout from the base. Record it in `reference/target.json`, with the index files that the builder writes.
2. In `child.py integrate`, for this layout, write `docs/plan-preflight.md` with the front matter that the builder needs (`gist: "Read when: ..."`). Then run the builder of the target in its write mode, so the index has the new entry. Keep the template layout (front matter key `gist: "Read me when: ..."`, or none where none is needed) as it is now.
3. In `render.py`, add the index files that the builder writes to the `touches` of `03-integrate` for this layout.
4. `child.py check-integrate` must fail if the doc has no front matter of the required form in this layout.
5. Add a test in `test_rollout.py` with a disposable target of this layout (a small copy of the real builder behavior is enough, or the real builder file copied from a clone at test time). Prove the old seed fails `check_context.py` and the new seed passes.

The operator applies the fix to the five blocked children with `fanout.py amend` (copy the new `tools/child.py` and the new `03-integrate` touches into each child plan). Do not run fanout yourself. Write how to do this in `fleet/README.md`, and record the finding in `records/pilot-lessons.md` as a fleet lesson.

## Done when

The gate passes and the step records the commands, results and revision. Keep the gate and scope from the plan branch.

## Resume notes

(none)

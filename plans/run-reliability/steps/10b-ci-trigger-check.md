---
id: 10b-ci-trigger-check
status: pending
depends_on: [10a-routed-docs-variant]
touches:
  - plans/run-reliability/fleet/child.py
  - plans/run-reliability/fleet/rolloutlib.py
  - plans/run-reliability/fleet/test_rollout.py
  - plans/run-reliability/fleet/seed
  - plans/run-reliability/records/pilot-lessons.md
lane: none
gate: python3 plans/run-reliability/fleet/test_rollout.py && python3 scripts/check_context.py
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Accept only a CI workflow that runs on pull requests

## Change

This is a repair step. The orchestrator added it on 2026-12-09 during step 10.

Three fleet findings from the publication of the first waves:

1. **Wrong workflow.** In one target the only workflow was a scheduled job (`on: schedule` and `workflow_dispatch`) with `contents: write` that rewrites the README. The agent step `03-integrate` added the checker to that job. `check-integrate` passed, because it looks only for the command text in a workflow. The check never ran on the pull request, and the scheduled job got a new way to fail. The operator fixed it with a follow-up: restore that workflow and add the read-only workflow that `child.py` writes for a target with no CI.
2. **Docker test image.** In one target the Docker test image copies all of `tests/` and only named scripts. The vendored test then failed in the image with `ModuleNotFoundError: plan_preflight`. The operator added `COPY scripts/plan_preflight.py ./scripts/plan_preflight.py` in a follow-up. The earlier controls rollout found the same class of problem (an allowlist `.dockerignore`).
3. **Flaky host checks.** A cancelled duplicate job and a job with an inconsistent status on the host needed a rerun. No tool change. Record it only.

Change the recipe:

- Audit facts (`rolloutlib.py`): for each workflow, record its triggers and its `permissions`. A workflow qualifies for the checker only if it runs on `pull_request` (or `push` to all branches) and does not need write permission for the job that gets the step. If no workflow qualifies, the target gets the script route that adds the read-only `plan-preflight.yml` (with `persist-credentials: false`).
- `check-integrate` must fail when the command is only in a workflow that does not qualify.
- Audit facts: detect a Dockerfile that copies `tests` but not all of `scripts`, and a `.dockerignore` allowlist. For such a target, `03-integrate` must make the image able to import `scripts/plan_preflight.py` (add it to the image, or to the allowlist), and the file goes into `touches`. Where the Docker test can run on the host, `04-verify` records its result. Do not run Docker in the unit tests; test the facts and the seed text.
- Add tests in `test_rollout.py`: a target whose only workflow is scheduled with write permission (must get the new workflow, and the old check fails), and a target with a Dockerfile of the kind above (the seed puts the Dockerfile in `touches`).
- Record the three findings in `records/pilot-lessons.md` under a "Fleet lessons" heading. Do not name private repositories.

## Done when

The gate passes and the step records the commands, results and revision. Keep the gate and scope from the plan branch.

## Resume notes

(none)

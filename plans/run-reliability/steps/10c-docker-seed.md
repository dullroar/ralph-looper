---
id: 10c-docker-seed
status: done
depends_on: [10b-ci-trigger-check]
touches:
  - plans/run-reliability/fleet/render.py
  - plans/run-reliability/fleet/child.py
  - plans/run-reliability/fleet/test_rollout.py
  - plans/run-reliability/fleet/seed
  - plans/run-reliability/fleet/README.md
lane: none
gate: python3 plans/run-reliability/fleet/test_rollout.py && python3 scripts/check_context.py
claimed_by: claude cli-default
claimed_at: "2026-12-09T15:35:33Z"
evidence: gate passed 2026-12-09 (driver-verified)
---

# Put the Docker facts into the child seed

## Change

This step finishes the part of step 10b that its `touches` did not allow. Read the Resume notes of [step 10b](10b-ci-trigger-check.md) first. The orchestrator left `render.py` out of the scope of 10b by mistake.

`rolloutlib.delivered()` now records `docker` facts (a Dockerfile that copies `tests` but not all of `scripts`, or a `.dockerignore` allowlist). Use them in the seed:

1. In `render.py` `seed_for`, add `info["docker"]["touches"]` to the `touches` of `03-integrate`, and copy `docker` into `reference/target.json`.
2. In `seed/steps/03-integrate.md`, add a line (filled only for such a target) that tells the agent to make the test image able to import `scripts/plan_preflight.py`: add a `COPY` line, or add the file to the allowlist. Never edit the pinned files.
3. If the Docker facts route a target without a workflow to the script route, route it to the agent step instead, as the renderer does for linter settings.
4. In `child.py verify`, where the target has a Docker test script and `docker` is on `PATH`, run it and record the result in `verify.json`. Where Docker is absent, record `not run` and do not fail.
5. Extend the seed test in `test_rollout.py`: the Dockerfile is in `touches`, and the line is in the step text.

The operator refreezes the inventory after this change. Do not run fanout.

## Done when

The gate passes and the step records the commands, results and revision. Keep the gate and scope from the plan branch.

## Resume notes

Done. Gate: `python3 plans/run-reliability/fleet/test_rollout.py` (13 tests OK) and `python3 scripts/check_context.py` (ok). Changed `render.py` (docker in touches, step line, route, target.json), `seed/steps/03-integrate.md`, `child.py` (docker result in verify), the seed test and `README.md`. The operator must run `reconcile --operator --refreeze`.

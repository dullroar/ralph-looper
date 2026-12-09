# Pilot lessons and fleet assignment

Base revision of this step: `c6cdfa312e85a142e8c0445926e754a389cf6f26` (plan branch, before the step commit). Template pin: `11adb408ed5b43cc79aca476c6a4cdb1eac663c9`. The pin did not change. No checker semantics changed.

## What the pilot showed

The pilot had three targets: `compliance_poc`, `agent-context` and `reg-driven-los-poc`. All three children finished in the first attempt. `wave pilot` re-ran at this revision and passed: `wave pilot: 3 published targets verified`. That command runs fanout verify, compares the receipts with the fetched default branches, compares the delivered file digests with the pin, and re-runs the CLI probes (unit tests, clean fixture, both negative fixtures, `--all`) and the driver probes (zero worker launches on both conflict fixtures).

| Finding | Cause | Change in this step |
| --- | --- | --- |
| 1. Target lint rejected the vendored files | The child verify step did not run the lint of the target. One target runs `ruff` in CI. Its CI also hides the lint command in a wrapper script (`scripts/dev.py check`), so a text search of the workflow does not find it. | `rolloutlib.lint_facts` reads the base and records `lint` (settings files, linters, direct CI lint commands) in `reference/target.json`. The renderer adds each settings file to `touches` of `03-integrate`, and the seed step tells the agent to exclude the two vendored files. A target with a settings file and no workflow now gets an agent step. `child.py check-integrate` reads each settings file for the two paths. `child.py verify` runs the CI lint commands. For ruff it also lints the two files with `--force-exclude`, which proves the exclusion without a wrapper command. |
| 2. CRLF index regenerated with LF | A hand commit left CRLF in a generated index. The diff shows the whole file. | `03-integrate` now tells the agent to write a whole-file line-ending change in the evidence. |
| 3. Publication | The operator publishes with push, PR, wait for all check runs on the exact child head, squash merge, deletion of the remote branch only, and a receipt. The local child branch stays until step 11. A locked credential store stopped the host tool once. | No tool change. The operator procedure is in `rollout.md` and `fleet/README.md` (receipt). Check the credential store before a wave, because publication needs it and the wave tools do not. |
| 4. `persist-credentials` | A workflow made by the script step had no `persist-credentials: false` on the checkout. | Decided once: the seed sets it. `child.py` `WORKFLOW_TEXT` has it, and the agent step says to set it on a new checkout step. Existing workflows stay as they are. |

Fleet lesson (step 10a). Five fleet children stopped as `blocked` at `03-integrate` after three attempts. Their targets route documents: `scripts/build_context_indexes.py` needs `gist: "Read when: ..."` front matter in each routed file and builds the index of `docs/README.md`. The script step wrote `docs/plan-preflight.md` with no front matter and did not rebuild the index, so `check_context.py` failed with "missing gist front matter". A script step gives the same result each time, so the retries could not help. Change: `rolloutlib.routed_layout` detects the layout, `reference/target.json` records `routed`, `child.py integrate` writes the front matter and runs the builder, `check-integrate` checks both, and the renderer adds the index file to `touches`. `test_rollout.py` has a disposable routed target. The old document fails `check_context.py` and the new one passes. The operator repair is in `fleet/README.md` ("Targets with routed docs"). Pilot targets did not use this layout, so they did not show it.

The linter scan at the actual bases of the remaining targets found settings files in two more: `sample_parse` (`[tool.black]`, `[tool.isort]`) and `dullroar_invoicing` (`[tool.ruff]`). Neither has a CI lint command, so their `lint.commands` list is empty. `dullroar_invoicing` gets the ruff probe on the two files. The other targets have no linter settings. The two pilot targets that are not the ruff target have no linter settings at their current default branch. The ruff target excludes both vendored files in `pyproject.toml` (the operator follow-up), so the pilot delivered state already holds the fix.

## Pilot bundle and amendments

- The pilot wave digest is `3e0e7ca0c509cda66de4b1c4dcea683e5e131dbb180b96095fcba995a184056a`. It was the same before and after this step. The seed change reaches only waves that render later.
- No fanout `amend` or `followup` was needed in this step. The lint fix of the pilot was one operator `fanout.py followup` commit in step 08. No pilot behavior that was delivered changes, so no pilot target needed a second verification beyond the `wave pilot` run above.
- The numbered waves were rendered twice. The first render used the seed without the `tools` field. No fanout state existed for them, so `render fleet --replace` (new in this step) set them aside under `replaced/` and rendered them again. This keeps the earlier files for the record.

## Partition of the inventory

`check_rollout.py inventory` reports `35 identities, current 1, adopt 29, outstanding 5, pilot 3`. `check_rollout.py prepared-fleet` reports `{'current': 1, 'outstanding': 5, 'wave': 29}`. Each identity is in exactly one group:

| Group | Count | Rows |
| --- | --- | --- |
| Pilot (wave `pilot`) | 3 | `compliance_poc`, `agent-context`, `reg-driven-los-poc` |
| Fleet (numbered waves) | 26 | see the waves below |
| Already current | 1 | `repo-template` |
| Outstanding | 5 | see below |

Waves, with five targets in each (the pilot ran all children in the first attempt, so the size stays small and the operator uses `--jobs 2`):

| Wave | Targets |
| --- | --- |
| `fleet-01` | `adversarial-review-prompts`, `debullshitifier`, `deterministic-controls`, `dream`, `duckdb-fs` |
| `fleet-02` | `dullroar`, `dullroar_invoicing`, `ffmpeg_mcp`, `fuzzy`, `fuzzy-examples` |
| `fleet-03` | `gpx_mcp`, `gpx_parser`, `learn-programming-the-weird-way`, `llmrc`, `lmdb-fs` |
| `fleet-04` | `metadata_driven_gx`, `metadata_mcp`, `pandoc_mcp`, `passphrase-deck`, `posh-flasher` |
| `fleet-05` | `private-scripts`, `sample_parse`, `ten-steps-to-linux-survival`, `vips_mcp`, `website` |
| `fleet-06` | `xaml-write-and-run` |

Outstanding rows and the next action for each:

| Row | Reason | Next action |
| --- | --- | --- |
| `ai-setup` | archived | None. The final coverage gate accepts an archived row only with its reason. |
| `dullroar_invoicing-private-archive-20261208` | archived | None. Same as above. |
| `as-built-docs` | inaccessible without operator credentials | The operator runs `render.py reconcile --operator --refreeze`. A repository that then reads as `adopt` joins the next numbered wave. |
| `aprende-a-programar-como-un-bicho-raro` | busy: four active plans | Catch-up wave. It needs an owner `adopt-with-active-plan` decision that names all four plans, or the wait for those plans. |
| `ralph-looper` (this repository) | busy: the active plan `run-reliability` | Catch-up wave with the same child `adopt-plan-preflight`. See below. |

## Catch-up waves and the parent repository

- A catch-up wave is a later `render fleet` after `reconcile --operator --refreeze`. The numbers continue after `fleet-06`. The LOS pilot target already has its owner decision and its pilot wave, so it needs no catch-up row unless its default branch gains a new active plan.
- The parent repository gets its own child `adopt-plan-preflight` with the branch `plan/adopt-plan-preflight` in its own clone. This name and branch differ from the parent plan (`run-reliability`, branch `plan/run-reliability`) and from every step branch. Run it from a separate clone, never from the worktree of this plan or of another running plan. The parent repository reads the checker through `lib/target_preflight.py`, so the child installs the pinned `scripts/plan_preflight.py` and its tests and fixtures as in every other target.
- Overlap of CI: this plan branch already adds six steps to `.github/workflows/context.yml`. The child of the parent repository also edits a workflow (the renderer prefers `context.yml`). Merge the plan branch into the default branch first. Then reconcile again, so that the child renders from the new base. Before the final proof in step 11, compare `.github/workflows/context.yml` of the default branch with both changes. The result must keep every parent step and the line that runs `scripts/plan_preflight.py --all`.
- Inventory refresh: the owner snapshot (`operator/owner-inventory-final.json`) can list a repository that is not in the frozen inventory. The `coverage` gate fails on it ("the refreshed inventory differs"). Then the operator runs `reconcile --operator --refreeze`. `classify` gives each new identity one of `current`, `adopt` or `outstanding` with a reason. `render fleet` makes a catch-up wave for each new `adopt` row. This step has no refreshed snapshot, so no new target exists to classify now.

## Commands and observed results

Run at the base revision above with the changes of this step.

| Command | Result |
| --- | --- |
| `python3 plans/run-reliability/fleet/test_rollout.py` | Ran 9 tests, OK (8 before this step, plus the lint test) |
| `python3 plans/run-reliability/fleet/render.py render fleet --size 5 --replace` | `waves: fleet-01, fleet-02, fleet-03, fleet-04, fleet-05, fleet-06` |
| `python3 plans/run-reliability/fleet/check_rollout.py inventory` | `inventory: 35 identities, current 1, adopt 29, outstanding 5, pilot 3` |
| `python3 plans/run-reliability/fleet/check_rollout.py prepared-fleet` | `prepared-fleet: {'current': 1, 'outstanding': 5, 'wave': 29}` |
| `python3 plans/run-reliability/fleet/check_rollout.py wave pilot` | `wave pilot: 3 published targets verified` |

Not verified here: the ruff probe in `child.py` (`ruff ... --force-exclude`) ran in no test, because `ruff` is not installed on this host and the shell denied `uvx ruff`. The tests cover the lint facts, the seed text and the wave replacement. A child that has `ruff` configured must show the probe result in its `verify.json` (`lint`). If the first fleet wave shows a problem with the probe (for example, ruff exits non-zero when all named files are excluded), fix `child.py` and run `render fleet --replace` before the operator provisions that wave.

## Fleet lessons

Three findings from the publication of the first waves (step 10b):

1. **A scheduled workflow is no CI.** In one target the only workflow was a scheduled job with `contents: write` that rewrites the README. The agent added the checker to that job. `check-integrate` passed, because it looked only for the command text. The check never ran on a pull request. Fix: `delivered()` lists as `workflows` only the workflows that run on `pull_request` (or on every `push`) and have no write permission. The others are in `other_workflows`. A target with no qualifying workflow gets the script route and the read-only `plan-preflight.yml`. `check-integrate` fails when the chosen workflow does not qualify.
2. **Docker test image.** In one target the Docker test image copied all of `tests/` and only named scripts. The vendored test failed in the image with `ModuleNotFoundError`. A `.dockerignore` allowlist causes the same fault. Fix: `docker_facts()` records the Dockerfiles that copy `tests` and not all of `scripts`, and an allowlist that does not let `scripts/plan_preflight.py` through. The field `docker.touches` lists the files that step 03 must change. No test runs Docker.
3. **Flaky host checks.** A cancelled duplicate job and a job with an inconsistent status needed a rerun on the host. No tool change. Rerun the job and go on.

## To resume

The runtime state is outside Git, under `$RALPH_WORK/ralph-looper/run-reliability/rollout/`. Rebuild the waves with the render command above if that directory is lost: the inventory, the pin and the seed in this directory give the same files. The operator runs step 10 wave by wave with `fanout.py`, `--jobs 2`, `--child-env RALPH_RUNNER`.

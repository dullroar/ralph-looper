# Rollout tools for the plan preflight

Read [the rollout procedure](../rollout.md) first. These tools prepare and verify the waves. They reuse `lib/fanout.py` to provision, run, resume and verify the child plans.

## Files

| File | Purpose |
| --- | --- |
| `render.py` | Pins the source, freezes the inventory and renders wave bundles |
| `check_rollout.py` | The independent verifier for the parent gates |
| `child.py`, `probe.py`, `seed/` | The child plan `adopt-plan-preflight`. The renderer copies them into each seed. |
| `rolloutlib.py` | Shared paths and Git access |
| `pin.json` | Template commit, blob IDs and SHA-256 digests of the checker, tests and fixtures |
| `test_rollout.py` | Tests with disposable Git remotes and fake children |

## Runtime files

All files with repository names are outside Git, in `$RALPH_WORK/ralph-looper/run-reliability/`.

| Path | Content |
| --- | --- |
| `operator/owner-inventory.json` | The owner snapshot from the operator (the denominator) |
| `operator/owner-inventory-final.json` | A new snapshot for the `coverage` gate |
| `rollout/inventory.json`, `rollout/freeze.json`, `rollout/history/` | The frozen dispositions and their digests |
| `rollout/run-reliability/` | The bundle for `--plan-dir` |
| `rollout/receipts/<repository-id>.json` | Publication evidence from the operator |
| `rollout/replaced/` | Pilot waves that were set aside before a run |

`REPOS_ROOT` is the parent directory of the clones. `RALPH_WORK` is the runtime root. The default values are the parent of this repository and `repo-work` in the home directory.

## Reconcile

```bash
python3 plans/archive/run-reliability/fleet/render.py reconcile --operator --refreeze
```

Without `--operator`, the tool uses no credential. It cannot read a private remote, so that repository stays `outstanding`. The operator runs the command above to classify private repositories.

A repository is `current`, `adopt` or `outstanding`. Each `outstanding` row has a reason. Correct the cause (fetch, update the default branch, stage a clean clone, or wait for the active plan), then reconcile again. `--refreeze` keeps the earlier inventory in `history/`.

## Render and run a wave

```bash
python3 plans/archive/run-reliability/fleet/render.py render pilot
python3 plans/archive/run-reliability/fleet/render.py render pilot <name> <name> --replace
python3 plans/archive/run-reliability/fleet/render.py render fleet --size 5
python3 plans/archive/run-reliability/fleet/render.py render fleet --size 5 --replace
```

The second command is only for a different pilot choice, before the first run. `render fleet` makes numbered waves for the ready targets that have no wave. After a later reconcile, it makes catch-up waves with the next numbers. `--replace` for `fleet` sets aside each numbered wave that has no fanout state and renders them all again. Use it after a change of the seed. A wave that has fanout state needs `fanout.py amend` or `followup`. The pilot wave is never touched by this option.

## Linters of the target

The renderer reads the base of each target. It records `lint` in `reference/target.json`: the settings files (`pyproject.toml` with `[tool.ruff]`, `[tool.black]` or `[tool.isort]`, `ruff.toml`, `.flake8`, `setup.cfg`, `tox.ini`), the linters they configure and the lint commands that CI runs directly. A target with a settings file but no workflow gets an agent step for `03-integrate`, because the step edits the settings file. That file is in `touches`.

The child adds the two vendored files (`scripts/plan_preflight.py`, `tests/test_plan_preflight.py`) to the exclude list of the linter. It never edits the pinned files. `check-integrate` reads each settings file for the two paths. `verify` runs the lint commands of CI. If ruff is configured, `verify` also runs `ruff check` and `ruff format --check` with `--force-exclude` on the two files, because CI can hide its lint command in a wrapper script. Without `ruff` on `PATH`, it uses `uvx ruff`.

New workflow files made by the script step set `persist-credentials: false` on the checkout. A new checkout step that an agent adds gets the same setting. The workflows that exist stay as they are.

## Docker test images

The renderer copies the `docker` facts of the inventory into `reference/target.json`. A target has these facts if a Dockerfile copies `tests` but not all of `scripts`, or if `.dockerignore` is an allowlist. The Dockerfile and `.dockerignore` go into `touches` of `03-integrate`. The step tells the agent to make the image able to import `scripts/plan_preflight.py`. A target with such facts and no qualifying workflow gets the agent step, not the script step.

`child.py verify` runs the Docker test script of the target (a file such as `scripts/docker-test.sh`) where `docker` is on `PATH`. It records the result in `verify.json` under `docker`. Without Docker, it records `not run` and does not fail. `check-verify` does not compare this field, because it depends on the host.

After a change of these rules, the operator runs `reconcile --operator --refreeze`.

## Targets with routed docs

Some targets use an older context layout. They have `scripts/build_context_indexes.py`. Each routed Markdown file needs front matter with `gist: "Read when: ..."`. The builder writes the index between the markers of `docs/README.md` (or `README.md`). The renderer detects this layout at the base and records `routed` (`builder`, `indexes`, `doc_index`) in `reference/target.json`. For this layout:

- `child.py integrate` writes `docs/plan-preflight.md` with the front matter, then runs the builder in write mode.
- `child.py check-integrate` fails if the document has no front matter of this form, or if `build_context_indexes.py --check` fails.
- `03-integrate` has `doc_index` in `touches`. The agent step also tells the agent to run the builder.
- The template layout (`scripts/build_indexes.py`) does not change.

To fix children that stopped as `blocked` at `03-integrate` (the operator does this, never an agent):

1. Render the new seed again: `render.py render fleet --replace` for waves without fanout state. For a wave with fanout state, go to the next step.
2. In each blocked child plan branch, copy the new `tools/child.py` and `reference/target.json` (it has `routed`) from the new seed. Put the new `touches` of the step `03-integrate` in the step file (add `doc_index`). Remove `docs/plan-preflight.md` if the child left it without front matter. Commit on `plan/adopt-plan-preflight`.
3. Record the commit: `python3 lib/fanout.py amend --plan-dir "$plan_bundle" --wave "$wave" --repo <name> --commit <sha> --reason "routed docs layout"`.
4. Set the step back to `pending` and run the wave again.

Then use the [wave commands](../rollout.md#launch-and-resume). Add these two items to `run`:

```bash
export RALPH_RUNNER="$tested_runner"
python3 lib/fanout.py run --plan-dir "$plan_bundle" --wave "$wave" --runner "$tested_runner" --agent "$child_agent" --jobs 2 --child-env RALPH_RUNNER
```

The child verify step fails without `RALPH_RUNNER`. A target with a workflow has an agent step `03-integrate`. A target without a workflow uses only script steps. The child name is `adopt-plan-preflight` in each target, also in the parent repository.

## Owner decisions

The owner can record decisions in `operator/owner-decisions.json` (outside Git, `schema` 1). `reconcile` reads it. A missing file means no decisions. A malformed file, an unknown `kind` or an unknown `repo_id` is an error.

| `kind` | Effect |
| --- | --- |
| `adopt-with-active-plan` | A target whose active plans are all in `plans` is `adopt`, not busy. The row keeps `active_plans` and sets `decision`. The other rules still apply. |
| `add-to-pilot` | Allows `render.py render pilot --add <name>`. The command appends the target to the pilot wave, also after a run. It refuses a target that is not `adopt` or is in a wave. The old wave file and digest stay in `bundle.json` (`history`) and `replaced/`. |
| `exclude` | Gives an archived repository the disposition `excluded`, with the `reason` of the decision. `reconcile` fails if the row is not archived in the snapshot. If a later `--refreeze` finds the row not archived, the row is classified again. |

An `exclude` record looks like this: `{"repo_id": 1, "name": "<repo>", "kind": "exclude", "reason": "<text>", "decided_by": "owner", "date": "YYYY-MM-DD"}`.

An excluded repository stays in the inventory, so the denominator does not change. `inventory`, `prepared-fleet` and `coverage` count `excluded` as a separate group. The `coverage` gate passes when every row is `current` or `excluded` by a valid decision. It prints the counts `current` (`newly adopted`, `already current`), `excluded` and `outstanding`, then one fixed label:

- Nothing excluded: `full fleet coverage`
- One or more excluded: `coverage: complete for N of M repositories; K excluded by owner decision`

Both gates accept a pilot of three only when an `add-to-pilot` decision names each added target. Without it, the limit is two. Fanout then provisions the new row and reuses the verified children.

## Publication receipt

Write one JSON file for each published target. Take the PR and CI values from the host.

```json
{
  "repo_id": 1,
  "base": "main",
  "child_head": "<head of plan/adopt-plan-preflight>",
  "merge": "squash",
  "merge_sha": "<merge commit>",
  "ci": {"conclusion": "success", "head_sha": "<child head>"},
  "pr": {
    "merged": true,
    "repository": "<owner>/<name>",
    "base": "main",
    "head_sha": "<child head>",
    "merge_commit_sha": "<merge commit>"
  }
}
```

For a merge that keeps ancestry, set `merge` to `ancestry`. Then `pr` is not necessary.

## Gates

```bash
python3 plans/archive/run-reliability/fleet/check_rollout.py inventory
python3 plans/archive/run-reliability/fleet/check_rollout.py wave pilot
python3 plans/archive/run-reliability/fleet/check_rollout.py prepared-fleet
python3 plans/archive/run-reliability/fleet/check_rollout.py wave fleet
python3 plans/archive/run-reliability/fleet/check_rollout.py coverage
```

The `wave` and `coverage` gates fetch from the remotes. The `coverage` gate also needs read access to each remote.

## Limits

- The driver probes use the Bash driver. The PowerShell driver uses the same `lib/target_preflight.py`, and step 06 tested it.
- The receipt carries the PR and CI metadata. The gate cannot ask the host. It compares the metadata with the fetched Git objects.
- An active plan is a held driver lock, or open steps on the default branch or on a checked-out plan branch.
- A delivered workflow that differs from the reviewed child head fails the gate. Review it, then run a follow-up.

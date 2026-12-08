# Roll out the plan preflight with a Ralph loop of Ralph loops

Use `run-reliability` as the parent. Use `adopt-plan-preflight` as the child in each repository that needs an update. Each child has its own goal, steps, gates, plan branch and runtime state. The parent resumes from wave records. The [archived controls rollout](../archive/controls-rollout/plan.md) used this arrangement. The [fanout guide](../../docs/fanout.md) gives the tool contract.

## Establish the denominator

At execution time the operator exports the authenticated, paginated list of **all repositories owned by the account**, including private repositories, into the protected runtime area. Record repository ID, name, visibility, default branch, archived state and observation time. Compare that list with the generated workspace registry and the canonical Git origins. Deduplicate by repository identity. Linked worktrees and alternate clones can supply context. Each repository has one rollout row. A missing clone needs staging. A repository without plans still needs the checker for its next plan.

For each target record the fetched default-branch SHA, checker digest or absence, CI entry point and any active plan. Classify the target as already current, needs adoption, or outstanding with a reason. A matching file alone cannot establish “already current”. Require the same CI, runner and clean/negative proofs as an adopted target. An archived or inaccessible repository remains visible to the owner. Do not silently change the denominator. Stage a clean clone at the correct base for a dirty or noncanonical checkout. Defer a wave that could interfere with ongoing work and retain its row.

Commit the seed, rendering rules, source pin and generic tests in the parent. Render target-specific manifests, seeds and receipts outside Git so private repository names stay with the operator. Use a stable bundle directory whose final component is `run-reliability` for all waves. Fanout uses this name in its state key. Record the frozen input and bundle digests. Fail on an unexpected digest change.

## What each child delivers

| Child step | Action | Gate |
| --- | --- | --- |
| Audit | Inspect the actual base, Python version, existing checker and CI. Identify target-specific files before finalizing the seed. | Match the pinned base and file digests. Identify the existing project checks or record their absence. |
| Install | Copy the exact template checker to `scripts/plan_preflight.py`, plus its matching tests and fixtures. Use a script route for byte-for-byte copying from the pinned seed payload. | Verify the checker blob against the source pin. Run the upstream test file through unittest discovery and exercise the CLI. Preserve any target-specific extensions by reviewing differences before replacement. |
| Integrate | Run `python3 scripts/plan_preflight.py --all` in the target’s normal CI. Add a focused job where none exists. Document the per-plan invocation and refresh generated indexes where applicable. | Existing checks and the added check pass. Prove CI invokes the checker. Preserve branch protections and existing controls. |
| Verify | From a clean target checkout run a clean fixture, the latent path-overlap fixture, the latent shared-lane fixture and the actual repository plans. Start the tested runner against scratch copies of passing and failing plans. | Clean returns 0. Both conflict fixtures return 1 and identify the expected steps and witness gate. The driver invokes the **target copy** and dispatches zero workers on conflict. Capture source pin, target commit and observed results. |

Use template commit `11adb408ed5b43cc79aca476c6a4cdb1eac663c9`, checker blob `f2c2fb7b840ceb1cc3473712e821b760d21a9c3d`, and the matching `tests/test_plan_preflight.py` and `tests/fixtures/plan_preflight/`. Step 07 reads these from Git objects at the pin. An empty `--all` run is valid in a project with no plans. The fixture probes remain mandatory. For an existing plan with a real conflict, preserve the failure, coordinate an amendment with that plan’s orchestrator, then rerun.

## Launch and resume

Use the runner tested in step 06. Keep its revision stable through a wave. The operator sets `REPOS_ROOT` and `RALPH_WORK` as required by fanout, supplies the inventory before step 07, and exposes the same bundle and state directories to the parent gates. Use separate child budgets. Start with two targets per wave in flight and one worker per child. Raise these limits only from pilot timings and quota. The following commands use `plan_bundle` for the rendered parent directory and `wave` for `pilot` or one numbered fleet wave.

```bash
python3 lib/fanout.py ready --plan-dir "$plan_bundle" --wave "$wave"
python3 lib/fanout.py run --plan-dir "$plan_bundle" --wave "$wave" --runner "$tested_runner" --agent "$child_agent" --jobs 2
python3 lib/fanout.py status --plan-dir "$plan_bundle" --wave "$wave"
python3 lib/fanout.py verify --plan-dir "$plan_bundle" --wave "$wave"
```

Use manifest columns `repo, base, child_plan, mode, source, run` in tab-separated files. Adoption rows use `seed` and `yes`. The operator’s `run` provisions missing children. After interruption, reuse the same wave and state. Record an approved seed correction with `amend` and post-run changes with `followup` as applicable. Rerun verified pilot probes after a recipe change. Keep worker credentials out of the child environment.

## Publish and verify

The operator publishes each child through its repository’s authorized review process after CI passes. For ancestry-preserving merges, use `fanout.py published` and verify the delivered files at the fetched remote default head. For a squash merge, the existing command cannot prove ancestry. Check the merged PR’s repository, base, exact reviewed child head and merge SHA against host metadata. Confirm the merge SHA is on the fetched default branch. In both cases compare delivered checker and integration files and rerun the probes at the fetched revision. Keep the child ref and gate records until fanout verification and the parent audit are complete.

The operator captures remote evidence with its own credentials. Parent gates independently recompute results from those receipts, fetched refs and clean scratch checkouts. Each gate must fail on missing, stale or contradictory evidence. Refresh the owner inventory and remote refs for the final audit. The parent closes only when the union of verified installations and verified already-current targets equals the complete target set.

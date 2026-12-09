---
id: 01-planner-guide
status: done
depends_on: []
touches:
  - docs/planning.md
  - docs/examples/parallel-plan
lane: none
gate: test -s docs/planning.md && python3 lib/pick_step.py ready docs/examples/parallel-plan --max 2 | python3 -c "import json,sys; assert [json.loads(x)['id'] for x in sys.stdin] == ['01-api','02-web']" && python3 scripts/check_context.py
claimed_by: claude cli-default
claimed_at: "2026-12-09T01:51:13Z"
evidence: gate passed 2026-12-09 (driver-verified)
---

# Write the plan author’s guide

## Change

Work from [the evidence](../evidence.md), the template at commit `11adb40`, and the current picker. Put the guide in `docs/planning.md`. A planner must be able to apply it in a repository that has only Git, Python and the existing runner.

1. Give a copyable worksheet for the observable result, editable source, derived files, callers, test fixtures, protected expectations, shared resources, gate command, shell and expected run time. Work an example in which a new registry entry affects an earlier count test. Explain how to tell an intentional cardinality invariant from incidental fixture setup.
2. Supply a small plan in `docs/examples/parallel-plan` with two independent producers (`01-api`, `02-web`) and one dependent verifier. Give the producers separate fragments. Have the verifier reject duplicate keys and a missing producer. Show the generator input and the output owner. Use real commands with repository-relative paths.
3. Explain dependencies, path overlap and lanes. Include one unsafe example, the failing pair, and a corrected dependency or split. A lane limits dispatch. A repository control can still reject two ready steps in that lane. Show the template preflight command, what its error and note mean, and how to handle a checkout without that script.
4. Give a job-sizing example for three ready steps, two CPU-heavy gates and one shared service. Explain why the driver’s batch barrier, a slow gate, and child plans affect elapsed time. Measure a representative gate alone and under expected load. Choose a gate timeout and keep the full integration check. Use a script route for a mechanical job with an independent gate.

Run the example in a scratch checkout. Record the exact invocation and observed batches. The first batch contains both producers. The verifier becomes ready only after both finish. Record a failing verifier probe as well as the successful run.

## Done when

The gate passes and the step records the commands, results and revision. Keep the gate and scope from the plan branch.

## Record

The example was at revision `462a493`. The scratch checkout was a clone of the step worktree in an untracked folder, `scratch-01/`, which was deleted afterwards.

Successful run:

```bash
git clone -q . scratch-01/ralph-example-01
git -C scratch-01/ralph-example-01 mv docs/examples/parallel-plan plans/parallel-plan
git -C scratch-01/ralph-example-01 commit -q -m "scratch: install the example plan"
bash ralph-looper --repo scratch-01/ralph-example-01 --plan parallel-plan --jobs 2
```

Observed: batch 1 was `01-api 02-web`. Batch 2 was `03-verify`. All three steps merged. The result was `ALL STEPS DONE`, exit 0, cost 0.

Failing verifier probes, with `python3 -I <scratch>/plans/parallel-plan/tools/registry.py`:

| Commands | Result |
| --- | --- |
| `fragment api`, then `build` | `FAIL missing producer: web`, exit 1 |
| add `api.users,/users` to `src/web.csv`, `fragment web`, then `build` | `FAIL duplicate key: api.users (api and web)`, exit 1 |

Preflight, with `scripts/plan_preflight.py` from a `repo-template` checkout (last change to that file: `11adb40`):

| Input | Result |
| --- | --- |
| unsafe pair with controls gates | 1 error, exit 1 |
| unsafe pair with `test -s` gates, `--notes` | 1 note, no error |
| unsafe pair with `02-web` after `01-api`, `--notes` | 0 errors, 0 notes |
| `docs/examples/parallel-plan`, `--notes` | 0 errors, 0 notes |

The step gate passed. The PowerShell driver was not run on the example. The times in the job-sizing example are illustrations, not measurements.

Left for the orchestrator:

- `docs/README.md` has no row for `planning.md`. The file is not in `touches`. Step 05 owns shared navigation.
- The runtime folder `ralph-example-01/` in the runner work directory remains. The agent was not permitted to delete it. It is safe to delete.
- `ralph-looper` reads `GATE_TIMEOUT_MIN` from the environment. `ralph-looper.ps1` does not. The guide uses `loop.yaml`, which both read.

## Resume notes

(none)

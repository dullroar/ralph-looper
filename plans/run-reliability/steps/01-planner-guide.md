---
id: 01-planner-guide
status: pending
depends_on: []
touches:
  - docs/planning.md
  - docs/examples/parallel-plan
lane: none
gate: test -s docs/planning.md && python3 lib/pick_step.py ready docs/examples/parallel-plan --max 2 | python3 -c "import json,sys; assert [json.loads(x)['id'] for x in sys.stdin] == ['01-api','02-web']" && python3 scripts/check_context.py
claimed_by: ""
claimed_at: ""
evidence: ""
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

## Resume notes

(none)

# Rollout: order, pilot and migration

The parent plan is `test-scheduling` in `ralph-looper`. Each other repository gets a child plan through the [fan-out tool](../../docs/fanout.md). The archived plan `run-reliability` used the same arrangement. Its [rollout record](../archive/run-reliability/rollout.md) gives the commands for the inventory, the waves and the publication proof. This plan uses them again and does not copy them.

## Order

| Phase | Where | What | Gate to the next phase |
| --- | --- | --- | --- |
| 1 | `ralph-looper` | Helpers, both drivers, the declaration of the runner itself, the guides | The replay of step 11 meets criteria 1 to 6 |
| 2 | `repo-template` | The declaration, the plan templates and three short rules | Published on the default branch; a fresh repository made from the template passes its full level |
| 3 | One pilot target | Audit, baseline, declaration, parity test, paired measurement | Criteria 7 and 8, and the owner decision of step 17 |
| 4 | The remaining targets, in bounded waves | The child for the shape of each target | Each child verified and published |
| 5 | `ralph-looper` | Coverage against the owner inventory, and the final check | Criterion 9 |

The runner comes first because one copy serves all targets, and because a target without the declaration is not affected. The template comes before the pilot so that the pilot uses the published template text. No target is asked to change a gate before the pilot has measured a gain.

## The pilot

The pilot is `vips_mcp`.

| Reason | Fact |
| --- | --- |
| It represents the largest shape with a real cost | 10 in-scope repositories run their tests through `scripts/test_docker.sh`. The suite of the pilot took 77 seconds for one run. |
| Its history shows the old habit | 9 of the 23 gates in its plans run the full Docker suite. |
| It has a shared resource | Each run builds an image and uses the Docker daemon of the host. This tests the exclusive lock. |
| It is safe to change | Public, clean, on its default branch, and no plan runs there. |

The pilot child has five steps:

| Child step | Action | Gate |
| --- | --- | --- |
| Audit | Record the base commit, the Python version, the CI commands, the suite time (three runs) and the test IDs of the full suite. | The record has each field. The three ID lists are equal. |
| Declare | Add `test-levels.toml` and the parity test. Full is the Docker suite, exclusive. Regression is the host-side test command, if the audit finds one that runs without Docker. | The validator passes. The parity test passes. The full level passes and its IDs equal the audit. |
| Measure | Run the fixture plan two times in scratch clones with a fake agent: the full command in each gate, then the new schedule. Three repeats each. | The record has both sets of counts and times. Criterion 7 holds, or the record says why not. |
| Probe | In a scratch clone, inject the shared-fixture fault and the cross-step fault of criterion 4. Start two exclusive checks at the same time. | Both faults are caught at the planned point. The lock records show no overlap. |
| Verify | Run the full level on the child head through the new driver. Check the evidence verdict. | The verdict is `fresh`. The existing checks of the target pass. |

If the pilot does not meet criterion 7, the fleet phase does not start. Step 16 records the numbers and the cause, and the owner decides in step 17.

## Migration for each shape

Step 16 assigns each remaining target to one row from the audit facts. The assignment is rendered outside Git, so that private repository names stay with the operator.

| Shape | How to recognize it | What the child does |
| --- | --- | --- |
| Long suite | The full suite takes longer than the threshold. The pilot sets the threshold. The start value is 120 seconds. | Declare regression and full. Add `escalate` rules from the audit. Record the plan-template text about focused gates. |
| Short suite | The full suite takes less than the threshold. | Declare full only. Gates stay as they are. The driver runs acceptance and records evidence. |
| Docker suite | The tests run through `scripts/test_docker.sh`. | As the pilot. Full is exclusive. If the IDs come from `unittest-verbose`, the audit checks them against the summary of the suite. Where logs split the report, the child writes the runner report to its own stream; a target with a clean report keeps its command. |
| Book or content | The gate is a build check or an exercise inventory. | Declare full from the existing release checks. No regression level. |
| No executable suite | Only the plan checker and the context checks run. | Declare full with those commands, or record "not applicable" with the reason. |
| No hosted tests | The audit finds tests that hosted CI does not run. | Declare full. Record the gap in the coverage record. Do not add a CI job without the owner decision of step 17. |
| Running plan | A plan runs in the target, or its checkout is on a plan branch. | Defer. Keep the row. Do not start a child beside a running plan. |

Rules for each child:

- Run the target's own checks and lint. Change no gate of an existing plan, no control, no pin and no required CI job.
- Take each command of the declaration from the audit of that target. Do not copy the commands of another target.
- A command for an `escalate` rule must exist and pass on the base commit before the rule is added.
- Use a script route for work that a command can do. Use a model only for the audit judgment and the rule text.

## Who is not in a wave

| Group | Count | Reason | Row in the coverage record |
| --- | --- | --- | --- |
| Deferred by the owner | 2 (`compliance_poc`, `reg-driven-los-poc`) | Other plans run there. The owner will revisit their structure afterwards. | `deferred`, with the measured numbers of the [findings](evidence.md) |
| Exempt by the owner | 4 (names in the operator record) | They do not build executable code and do not follow the template shape. | `exempt` |
| Archived repositories | From the inventory | Read-only on the host. | `excluded`, as in `run-reliability` |

The operator record is `operator/owner-decisions.json` in the runtime directory of this plan. It is outside Git.

## Publication

The operator publishes each child through the review process of its repository, after hosted CI passes on the exact head. For a squash merge, use the proof that the `run-reliability` rollout describes. The parent gates read the receipts and the fetched default branches. A seeded child, a local pass or a green check alone does not satisfy a parent gate.

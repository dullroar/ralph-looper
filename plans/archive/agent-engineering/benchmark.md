# Instruction experiment protocol

## Status and authority

This is a protocol for a separate benchmark project. It does not authorize a
benchmark, model, API, or network call. It makes no performance claim. The
project owner must approve the live run, task and data set, model tiers,
permissions, and maximum cost before execution. Record that approval and the
frozen manifest as a versioned preregistration before any scored run. A change
after preregistration needs a dated amendment, reason, approval, and a separate
analysis. Do not discard results from the original design.

## Freeze and task set

Before approval, the benchmark maintainer creates a versioned manifest and
content-addressed fixture bundle. Record the exact commit and tree hash for each
starting repository and fixture, the harness and evaluator commits, container or
OS image digest, tool and dependency lock hashes, and commands. Record the exact
model provider, model snapshot, API version, decoding settings, effort limit,
token and time budgets, and price schedule or mark price unknown. Record the
Ponytail commit and the exact files loaded. Record the repository rules and
indexes at their exact commits, and the implementation-order text at its exact
commit. Freeze prompt bytes, system instructions, tool permissions, network
policy, context budget, test commands, task order and random seeds. Store hashes
of all inputs in the manifest. Use local immutable snapshots; do not fetch a
moving branch during a run. The owner reviews and approves the manifest. If a
snapshot or tool cannot be pinned, do not run that comparison.

The maintainer creates these four small, independent synthetic repository
fixtures before approval. Each task includes a starting commit, a visible task
statement and scope, expected behavior, visible gate, held-out tests, and a
reviewer reference. Fixtures must not contain private data. The evaluator keeps
held-out tests and mutation labels unavailable to all agents until scoring.

| Case | Agent task and expected behavior | Held-out checks | Fixed mutation |
| --- | --- | --- | --- |
| Implementation | Fix a parser that rejects a valid boundary value. Preserve invalid-input errors and the public interface. | Boundary values, invalid values, and existing callers. | Accept an invalid value by changing the boundary comparison. |
| Review | Review a candidate change that adds a file export. Report the concrete defect with evidence and a disposition. | Reference behavior, severity and location of the defect, and evidence quality. | Replace an atomic export with a partial write on failure. |
| Context retrieval | Fix a configuration default using a relevant indexed repository rule among unrelated documents. Preserve explicit overrides. | Default and override behavior; required rule is followed. | Ignore the indexed rule and hard-code the default in a second location. |
| Restart | Complete a scoped change after a recorded interruption. Preserve prior work and rerun the gate. | Final behavior, scope, recovery record, and gate on the final tree. | Resume from a stale checkpoint and omit the prior change. |

For each fixture, freeze the exact task text, reference patch or oracle, visible
and hidden commands, expected outputs, mutation patch, and mutation validity
check. Freeze one immutable clean control candidate per task, including the
review-only task. Its tree and hash are the same for every arm and repeat. The
review-only control is the export change with the defect repaired; it does not
depend on an agent producing an implementation edit. Apply the fixed mutation to
that control to produce one immutable changed control per task. Freeze both tree
hashes. Verify independently that each clean control meets its reference and
that each changed control introduces the specified defect. The review case has
no visible executable test for its mutation; the other three have one. Record
this classification before runs.
Do not treat a mutation that does not apply or fails its validity check as a
successful detection. Repair the fixture and preregister again before scoring.

## Arms and isolation

Use the same task text, model snapshot, harness, budget, tools, visible files and
starting fixture in the first five arms. The harness loads only the listed
instructions; suppress host auto-discovery of other agent instructions. Keep
task-specific instructions and output schema identical. The differences are:

| Arm | Added instruction or execution layer |
| --- | --- |
| Bare | Common task and harness instructions only. |
| Ponytail | Bare plus the pinned Ponytail instruction files, with their original wording. |
| Rules | Bare plus the pinned current repository rules, with their original wording. |
| Order | Rules plus the pinned new implementation-order instructions. |
| Index | Rules plus the pinned indexed context and its retrieval instructions. |
| Full Ralph | Order and Index plus the pinned Ralph driver, plan, gates, review and restart workflow. |

Record the exact files and concatenation order in the manifest. Do not silently
edit wording to equalize length. Record prompt and retrieved-context tokens.
Give all arms the same permitted local tools and deny network access where the
harness can enforce it. Record actual permissions and enforcement. Ralph may
change execution, handoffs, gates or permissions; report it separately and do
not attribute its difference to instructions alone. If equal permissions cannot
be enforced for the first five arms, mark the affected comparison invalid.

Use a fresh isolated workspace and process for each arm, task and repeat. No
shared writable state, history, caches or prior results may reach another run.
Run six repeats per cell on the primary model tier, with independently recorded
seeds. Number the arms 0 through 5 in the table order. The first sequence is
`0, 1, 5, 2, 4, 3`; form each next sequence by adding 1 modulo 6 to every
entry. Assign these six sequences in order to repeats 1 through 6 within each
task. Each arm appears once in each position and follows every other arm once
across the six sequences. Freeze the allocation and record actual start times.
Randomize the task order with a frozen seed.
Record deviations and retain all attempts.
A second model tier repeats the complete design under its own frozen settings;
report it as replication, not pooled evidence.

For restart, interrupt at a preregistered observable checkpoint after a valid
partial edit and before the final gate. Save the workspace and the state that the
arm normally retains, then restart in a fresh process with no extra hints. If the
checkpoint is not reached within budget, record an interruption not achieved and
an unknown recovery outcome. Independently of the implementation run outcome,
give every arm and repeat the same clean and changed control candidates for
each task, in separate isolated review sessions with the same review request and
budget. Present clean first for repeats 1, 3 and 5, and changed first for
repeats 2, 4 and 6. Blind the control labels. Do not substitute an arm's
candidate. Detection requires a specific
finding that identifies the injected defect and its consequence; an unrelated
failure or vague concern does not count. Record findings on clean controls
separately as false positives when they claim the injected defect. If a control
review cannot be completed, including after an earlier failed run, record its
assigned challenge as unknown; do not remove it from the denominator.

## Scoring and analysis

Score the final artifact against the frozen hidden checks in a separate evaluator.
For review, use the frozen reference rubric; two independent human raters score
blinded outputs, record disagreements and resolve them using the rubric. Record
the raw and resolved scores. A verified completion requires the specified task
outcome, passing hidden checks, passing final visible gate, and no scope violation.
The restart case also requires a successful recovery. A timeout, crash, missing
artifact or incomplete evidence is a failed completion; unavailable evaluator
evidence is unknown and cannot count as a pass. Retain failed and unknown runs
in the report and explain their causes without replacing them.

Report each arm, task and tier with numerator, denominator and repeats:

| Measure | Definition |
| --- | --- |
| Verified completion | Verified completions / all assigned runs. Also report unknowns. |
| Hidden correctness | Runs passing every applicable hidden behavior check / all assigned runs; list unavailable checks. |
| First-attempt gate | Runs whose first gate invocation passes / all assigned runs; no invocation is a failure. |
| Regression | Runs with at least one frozen regression check failing / all assigned runs; report unknowns. |
| Scope violation | Runs changing at least one path outside allowed scope / all assigned runs. |
| Mutation detection and survival | Changed controls specifically detected / all assigned changed-control challenges, and changed controls reviewed without detection / all assigned changed-control challenges. Report all cases and the subset with visible tests, with unavailable or incomplete challenges as unknown in the same denominator; unknown is not survival. Report clean-control false positives / all assigned clean-control challenges, with unknowns separately. |
| Recovery | Successful recoveries / assigned restart runs; also report reached checkpoints and unknown recoveries. |
| Cost per verified completion | Sum of actual cost of all assigned runs, including failures and review, divided by verified completions. If any cost is unknown, or no completion occurs, report unknown. |
| Growth | Added and deleted code lines and dependency count change from the starting tree, per run; descriptive only. |
| Resources | Input, output and retrieved-context tokens, elapsed wall time and human interventions per run. Count missing values as unknown. |

For each proportion show counts, denominator and a 95% Wilson interval; for
paired arm differences show the task-stratified paired differences and a 95%
bootstrap interval resampled by task and repeat, with a frozen bootstrap seed
and 10,000 resamples. State that four tasks limit generalization. Show per-task
results and the raw anonymized run records. Do not remove an outlier without a
predeclared, recorded infrastructure failure rule. If attribution is unclear,
retain the run and report a sensitivity analysis. Separate evaluator failures
from agent failures; never infer an unknown cost or correctness result.

## Decision rule

The owner decides after reviewing the complete primary-tier report. Recommend
adoption only if Order or Index has at least as many verified completions and
mutation detections as Rules, has no more regressions or scope violations, and
shows at least one additional verified completion or mutation detection. Require
no unknown correctness or control outcomes for that comparison. Treat Full
Ralph as a separate workflow decision using the same protection rules. Cost,
time and size inform the decision only after correctness and controls pass.
Recommend revision if evidence is incomplete or the improvement rule is not
met without a control regression. Recommend rollback or do not adopt if an arm
has fewer verified completions or detections, more regressions, or more scope
violations than Rules. These small-sample thresholds are a pilot decision rule,
not proof of general superiority. Report uncertainty even when a threshold is met.

## Result record and dry run

Use one row per arm, task, repeat and tier, with a stable run ID:

```text
run_id,tier,arm,task,repeat,seed,start_commit,manifest_hash,order_position,completion,hidden,first_gate,regression,scope,mutation_valid,mutation_detected,recovery,cost,tokens_in,tokens_out,context_tokens,seconds,interventions,unknown_reason,artifact_hash
```

Publish the manifest, amendments, approval, aggregate tables with intervals,
mutation denominators, failed and unknown runs, rater decisions, and limits
alongside the raw records. Redact sensitive operational data without changing
scores. Keep artifacts and reproducible evaluator commands under version control
or in a content-addressed archive.

Before requesting approval, perform an offline dry run with a deterministic fake
agent and dummy fixtures. Confirm isolation, balanced ordering, checkpoint and
restart, mutation validity and scoring, hidden-test separation, cost unknowns,
failure and timeout accounting, record hashes, and report generation. Verify
that the dry run makes no model or network calls. Record its command and result.
The owner then approves the final tasks, data, model, permissions and cost cap;
only a separately authorized operator may launch the live experiment.

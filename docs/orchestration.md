# Orchestrator guide: first failure, handoff and follow-up

Use this guide when you run a plan: after a failure, a wait, a new finding or a change of operator. To write a plan, start with the [plan author's guide](planning.md). For executors and driver checks, see [routing.md](routing.md).

## Roles

| Role | Does | Does not |
| --- | --- | --- |
| Planner | Writes steps, traces inputs, validates the graph before launch. | Launch a plan with a known gap. |
| Worker | Does one step. Writes Resume notes. | Change its gate or scope. Say that a step passed. |
| Orchestrator | Reads failures, amends the plan inside the approved goal, adds repair steps, reconciles, resumes. | Change acceptance criteria, authority or budget. |
| Operator | Does operator steps, publication, settings and credentials. Runs fan-out and the pusher. | Delegate these actions to an agent. |
| Owner | Decides about acceptance criteria, authority and budget. | |

One person can have more than one role. An agent never gets the operator or owner actions.

## First look

All paths below are in the work directory `$RALPH_WORK/<repo>/<plan>/` (default base: `repo-work` in your home directory).

| File | Content |
| --- | --- |
| `driver.out` | Batches, results, diagnostics and usage blocks. Read the first failure, not only the last. |
| `logs/gate-<step>.out` | Output of the last driver gate of the step. |
| `logs/<step>-<time>.json`, `.json.err` | Output of the worker or script. |
| `logs/scope-<step>.out`, `logs/secret-guard-<step>.out`, `logs/merge.err` | Scope, secret and merge failures. |
| `evidence.jsonl` | One record for each check: the tree, the command, the result, the time and the conditions. `--evidence` reads it. |
| `logs/check-<step>-<level>.out` | Output of the owed level of a step. `logs/checkpoint-<level>-<commit>.out` has the output of a checkpoint or of acceptance. |
| `worktrees/<step>/` | Saved work of an unfinished step. `worktrees/_plan/` is the plan branch. |
| `attempts/<step>`, `base/<step>` | Attempt count, and the plan commit from which the step started. |
| `reconcile/<step>.json`, `ledger.jsonl` | Reconciliation records and usage records. |

A new gate run replaces the gate log. Copy it before you start the driver again.

### Driver status and read-only inspection

`--status` and `--reconcile-status` start no worker and run no gate. But they are driver commands: they can create the work directories, the plan branch and the plan worktree, and they prune lost worktrees.

For an inspection that changes nothing, use these commands from the runner checkout:

```bash
python3 -I lib/pick_step.py explain "$RALPH_WORK/<repo>/<plan>/worktrees/_plan/plans/<plan>" --max 2
python3 -I lib/resume_step.py --inspect <repo-path> <plan> "$RALPH_WORK/<repo>/<plan>" <step>
python3 lib/report.py --ledger "$RALPH_WORK/<repo>/<plan>/ledger.jsonl"
```

`explain` shows one batch from the declared constraints. It does not know about retained worktrees unless you give them with `--active`.

### Commands in both shells

| Action | Bash | PowerShell 7 |
| --- | --- | --- |
| Start or resume | `./ralph-looper --repo R --plan P --jobs 2` | `./ralph-looper.ps1 -Repo R -Plan P -Jobs 2` |
| Driver status | `./ralph-looper --repo R --plan P --status` | `./ralph-looper.ps1 -Repo R -Plan P -Status` |
| Stop after this batch | `./ralph-looper --repo R --plan P --pause` | `./ralph-looper.ps1 -Repo R -Plan P -Pause` |
| Remove the pause | `./ralph-looper --repo R --plan P --resume` | `./ralph-looper.ps1 -Repo R -Plan P -Resume` |
| Another agent after a limit | `./ralph-looper --repo R --plan P --agent codex` | `./ralph-looper.ps1 -Repo R -Plan P -Agent codex` |
| Look at a retained step | `./ralph-looper --repo R --plan P --reconcile-status S` | `./ralph-looper.ps1 -Repo R -Plan P -ReconcileStatus S` |
| Reconcile | `./ralph-looper --repo R --plan P --reconcile S --plan-head SHA --reason "why"` | `./ralph-looper.ps1 -Repo R -Plan P -Reconcile S -PlanHead SHA -Reason "why"` |
| Reconcile and check, no worker | add `--verify-only` | add `-VerifyOnly` |
| Read a gate log | `cat "$RALPH_WORK/<repo>/P/logs/gate-S.out"` | `Get-Content "$env:RALPH_WORK/<repo>/P/logs/gate-S.out"` |

The PowerShell driver runs gates with `pwsh` unless `loop.yaml` has `gate_shell: bash`.

## Decision table

Repeat an attempt only with a changed input, a diagnostic that the worker can act on, or evidence of a transient fault. A different model cannot fix a missing input path or an old step base.

"Resume" means: run the start command again.

| Case | Read | Action and command | Who | Retry when | Stop when |
| --- | --- | --- | --- | --- | --- |
| **Implementation failure** (`gate FAILED`) | `logs/gate-<step>.out`, Resume notes | Resume. The worker continues in the same worktree. After one failure, the driver uses `fallback` and the standard tier. | Orchestrator | The log names a defect inside `touches`. | The step is `blocked` (`max_attempts`, default 3), or the cause is outside the step. |
| **Unchanged repeat** (`NEEDS ORCHESTRATOR`, reason `unchanged-repeat`) | Two gate logs, the diff of the step branch | The driver stopped the step. See [NEEDS ORCHESTRATOR](#needs-orchestrator). | Orchestrator | An input changed. | Nothing changed. Do not buy a third equal attempt. |
| **Failed owed check** (`result: <step> ... stage escalation`) | `logs/check-<step>-<level>.out`, the `owed` lines of `lib/levels.py` | The step changed a sensitive path, so the driver ran a broader level before the merge, and it failed. Fix the cause in the step worktree, or amend the plan. The attempt is counted. Resume. | Orchestrator | The log names a defect that the step caused. | The level fails for a cause outside the step. Do not lower the level: that is an owner decision. |
| **Failed checkpoint** (exit 13, `CHECKPOINT FAILED`) | The line with `first failing merge`, `logs/checkpoint-regression-<commit>.out` | No worker starts and no attempt counts. Read the failing merge. Add a repair step on the plan branch, or revert that merge. Resume. The driver checks again before it starts any step. See the [example](#after-a-checkpoint-fails). | Orchestrator | The repair step is committed. | The failure is old or does not come from the plan. Ask the owner. |
| **Failed acceptance** (exit 13, `ACCEPTANCE FAILED`) | `logs/checkpoint-full-<commit>.out` | All steps are done, but the full level fails on the plan head. Add a repair step. Do not weaken the level. Resume. | Orchestrator | The repair step is committed. | The test is wrong: the owner decides. |
| **Stale evidence** (`--evidence` prints `stale` or `missing`) | `--evidence` output, `evidence.jsonl` | The plan head, the command or the declaration changed after the record. Run `--check regression` or `--check full` on the plan head. A pass writes a new record. | Orchestrator | The head changed. | The check fails: handle it as a failed checkpoint. |
| **Owed contract check** (acceptance names a contract and a consumer) | `python3 lib/contracts.py status REPO PLAN WORK` | A step changed a path that other repositories use. Ask the operator to run `python3 lib/contracts.py run REPO PLAN WORK` with `REPOS_ROOT`. See [fan-out](fanout.md#contract-checks). | Operator | The consumer is under `REPOS_ROOT`. | The consumer has no check for the contract. The owner decides. |
| **Gate timeout** (`gate timeout`) | Gate log, host load | Run the gate alone in the step worktree and measure it. Change `gate_timeout_minutes` in `loop.yaml` on the plan branch, or lower the load. Resume. | Orchestrator | The gate passes alone, or the cause of the load is gone. | The gate hangs alone. That is a defect: treat it as an implementation failure. |
| **Scope rejection** (`changed files outside touches`) | `logs/scope-<step>.out` | If the file is necessary, amend `touches` on the plan branch. Reconcile with `--verify-only`. If not, remove the change in the step worktree, commit and resume. | Orchestrator | `touches` changed or the change is gone. | The file belongs to another step or to a protected expectation. |
| **Stale retained worktree** (`AMENDED STEP`) | `--reconcile-status <step>` | Finish the dependencies. Review the plan head. Reconcile. Do not delete the worktree. `HELD STEP`: correct the dependency or status first. | Orchestrator | Reconciliation succeeded. | Reconciliation is `REFUSED`. Do what the message says. |
| **Merge conflict** (`MERGE CONFLICT`) | `logs/merge.err` | See [merge conflict](#merge-conflict). | Orchestrator | The conflict is committed in the step worktree and `base/<step>` is updated. | Two steps own one file. Correct the plan first. |
| **Operator wait** (exit 12, `waiting for operator`) | The step file, `logs/gate-<step>.out` | Do the action in the step file. Commit its record where the gate reads it. Resume. No attempt is counted. | Operator | The action is done. | The action needs an owner decision. |
| **Usage limit** (exit 75, or the driver sleeps) | `driver.out` | With `--on-limit handoff`, resume with another `--agent`. With `wait` (default), the driver sleeps and continues. No attempt is counted. A step with `agent:` ignores `--agent`. | Orchestrator | Budget is available. | No approved executor has budget. Ask the owner. |

Exit 11 also means a [preflight failure](#automatic-target-preflight). Exit 10 means a pause, a stop, the iteration budget or the cost cap. Exit 13 means that a checkpoint, acceptance or `--check` failed.

### NEEDS ORCHESTRATOR

After a failed attempt, the driver decides if one more attempt can help. If not, it blocks the step at once. It records the disposition `escalated` and prints one line: `NEEDS ORCHESTRATOR: <step>: <reason>`. You do not have to compare two logs by hand. The driver does it. A worker word can stop a step. It can never pass one: the gate decides.

| Reason | Meaning | The orchestrator does |
| --- | --- | --- |
| `worker-blocked` | The worker ended with `blocked`. | Read Resume notes. Supply the missing input or path in a plan commit, or ask the owner. Then [open the step](#a-blocked-step). |
| `no-progress` | The worker ended with `partial` and the tree did not change. | Split the step, or add the missing information to the step file on the plan branch. Then open the step. |
| `timeout-no-progress` | The worker timed out and the tree did not change. | Measure the worker. Split the step or set `step_timeout_minutes` from the measured times. Then open the step. |
| `unchanged-repeat` | The tree equals the tree of the last failed attempt. | Read both gate logs. Change an input: the step text, `touches` or a dependency. Do not buy a third equal attempt. |
| `script-unchanged` | A `script` step failed again and the plan commit did not change. | Correct the `run` command, the gate or the input on the plan branch. A model does not replace a script. |

In the record of 2026-12-14, a retry after "the worker finished and the gate failed" merged 17 of 19 times. A retry after `blocked` or `partial` merged 0 of 18 times. So the driver keeps the first retry and stops the second kind.

### Prefer a check of saved work to a new worker

- After an amendment, `--reconcile ... --verify-only` runs the gate, scope, secret and merge checks on the saved work. It starts no worker. A failed check uses no attempt.
- Reconciliation needs a clean step worktree. Commit or remove uncommitted changes first.
- `--verify-only` needs an amendment. Without one, run the gate by hand in the step worktree. This tells you if the work passes. Only a driver run can merge it.

### A blocked step

The driver commits `status: blocked` on the plan branch. To open the step again, set `status: pending` in a plan commit together with your correction. Then set the number in `attempts/<step>` to `0`. Reconciliation does not reset attempts. Record why you reset them.

### Merge conflict

The driver aborts the merge and keeps the step worktree. In the step worktree, run `git merge plan/<plan>`, resolve the conflict and commit. Then write the output of `git rev-parse plan/<plan>` to `base/<step>`. Without this, the scope check counts the files of other steps as changes of this step. Resume.

## Jobs, load, cost and timeouts

- `jobs` is an upper bound. The picker starts fewer steps when dependencies, path overlap or lanes do not permit more.
- A batch is a barrier. The next batch starts when each step of this batch finishes. An early step waits for the slowest one.
- Gates run in parallel with each other and with workers. Measure a gate alone and under load. See [planning.md](planning.md#4-choose-the-number-of-jobs).

| Setting in `loop.yaml` | Default | Meaning |
| --- | --- | --- |
| `jobs` | 1 | Most steps in one batch. In `ralph-looper`, `--jobs 1` does not replace this value. `-Jobs 1` in PowerShell does. |
| `max_attempts` | 3 | Failed attempts before `blocked`. |
| `step_timeout_minutes` | 45 | Time for one worker or `run` command. |
| `gate_timeout_minutes` | 15 | Time for one driver gate, and for the target preflight. |
| `max_usd` | 0 (no cap) | Cap on the recorded cost of all runs in the ledger. The driver checks it between batches, so one batch can pass it. |
| `max_step_usd` | 6 | Budget flag for one Claude worker. |

The Bash driver also reads `MAX_ATTEMPTS`, `STEP_TIMEOUT_MIN`, `GATE_TIMEOUT_MIN` and `MAX_USD` from the environment. The PowerShell driver reads `loop.yaml` only.

## Automatic target preflight

Before it starts a worker, each driver runs `scripts/plan_preflight.py plans/<plan>` of the target repository. It uses the committed copy on the plan branch, not a worker copy or an uncommitted edit. It checks at each launch, and again in a run when `scripts/` or `plans/<plan>/` changed, for example after an amendment or a new step.

- Pass (notes included): `preflight: passed at plan commit <sha>`.
- Conflict or checker error: the original diagnostic, then `PREFLIGHT FAILED: no worker started`, exit 11. No attempt is counted. Correct the plan or the checker on the plan branch, then resume.
- No checker (legacy checkout): `preflight: NOTICE: ... The plan is NOT CHECKED. Dispatch continues for compatibility.` Do not record this as a pass.

For a missing or out-of-date checker, use the [fleet rollout](../plans/archive/run-reliability/rollout.md). It gives the pinned source. `--reconcile --verify-only` starts no worker and does not run the checker.

## Before launch: the planner finds a missing source

A draft step adds the route `api.orders`. Its `touches` has only the generated fragment. The planner traces the generator before the launch. Run the commands of this guide from the root of a checkout of this repository, in one shell.

<!-- run: trace -->
```bash
grep -n '"src"' docs/examples/parallel-plan/tools/registry.py
```

<!-- expect: trace -->
```text
with open(PLAN / "src" / f"{name}.csv"
```

The fragment is derived from a CSV source. A worker with the draft scope can only edit the output, and the gate then finds it stale. Correct the step before launch:

```yaml
touches:
  - plans/parallel-plan/src/api.csv
  - plans/parallel-plan/fragments/api.json
```

## After launch: the orchestrator finds a defect

The example uses [the parallel plan](examples/parallel-plan/plan.md) and adds a closing step. The owner requires the route `web.help` in the final registry. No step supplies it. All steps are `script` steps, so the example needs no model. The scratch clone has no `test-levels.toml`, so the driver runs it as a target without levels (no checkpoint, no acceptance). `../parallel-demo` and its runtime directory must not exist.

<!-- run: env -->
```bash
export RALPH_WORK="${RALPH_WORK:-$HOME/repo-work}"
demo=../parallel-demo
work="$RALPH_WORK/parallel-demo/parallel-plan"
plan_wt="$work/worktrees/_plan"
```

### 1. Set up and preview

<!-- run: setup -->
```bash
git clone -q . "$demo"
git -C "$demo" mv docs/examples/parallel-plan plans/parallel-plan
git -C "$demo" rm -q test-levels.toml
cat > "$demo/plans/parallel-plan/steps/04-close.md" <<'EOF'
---
id: 04-close
status: pending
depends_on: [03-verify]
touches:
  - plans/parallel-plan/close.txt
lane: none
agent: script
run: true
gate: python3 -I plans/parallel-plan/tools/registry.py build && grep -c web.help plans/parallel-plan/out/registry.json
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Closing check

A registry built from the merged fragments has the route `web.help`. Git ignores `out/` in this repository, so the gate builds the registry.
EOF
git -C "$demo" add plans
git -C "$demo" commit -q -m "scratch: install the example plan"
python3 -I lib/pick_step.py explain "$demo/plans/parallel-plan" --max 2
```

<!-- expect: setup -->
```text
"selected": [
"01-api",
"02-web"
```

### 2. Launch

A `script` step that fails gives the same result again until the plan changes. So the driver does not repeat it: it blocks the step at once and prints `NEEDS ORCHESTRATOR`. The iteration budget of 3 stops the run after that batch.

<!-- run: launch exit=10 -->
```bash
./ralph-looper --repo "$demo" --plan parallel-plan --jobs 2 --max-iterations 3
```

<!-- expect: launch -->
```text
batch 1: 01-api 02-web
batch 2: 03-verify
batch 3: 04-close
result: 04-close gate FAILED (gate exit 1, worker exit 0, attempt 1/3
NEEDS ORCHESTRATOR: 04-close: script-unchanged
iteration budget reached
```

### 3. Save the evidence

Copy the gate log. Reproduce the failure on the plan head and record that commit.

<!-- run: evidence exit=1 -->
```bash
mkdir -p "$work/evidence"
cp "$work/logs/gate-04-close.out" "$work/evidence/gate-04-close.first.out"
git -C "$plan_wt" rev-parse HEAD
cd "$plan_wt"
python3 -I plans/parallel-plan/tools/registry.py build && grep -c web.help plans/parallel-plan/out/registry.json
```

<!-- expect: evidence -->
```text
0
```

The build succeeds, but the route is not there (count `0`). The defect is in the source of the producer `web`. The closing step cannot fix it: its `touches` does not have the source. The owner of the repair is the orchestrator of this plan. The acceptance criterion does not change.

### 4. Append a narrow repair

Add one step. Make it a dependency of the closing step. The driver blocked the closing step, so the same commit opens it again (`status: pending`, see [a blocked step](#a-blocked-step)). Commit on the plan branch while no driver runs. Put the reason in the commit message.

<!-- run: amend -->
```bash
cat > "$plan_wt/plans/parallel-plan/steps/03b-help.md" <<'EOF'
---
id: 03b-help
status: pending
depends_on: [03-verify]
touches:
  - plans/parallel-plan/src/web.csv
  - plans/parallel-plan/fragments/web.json
lane: none
agent: script
run: echo web.help,/help >> plans/parallel-plan/src/web.csv && python3 -I plans/parallel-plan/tools/registry.py fragment web
gate: python3 -I plans/parallel-plan/tools/registry.py check-fragment web && grep -c web.help plans/parallel-plan/fragments/web.json
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Add the missing route

Finding: the closing gate printed `0` for `web.help`. Add the route to the source of `web`.
EOF
sed -i -e 's/^depends_on: \[03-verify\]$/depends_on: [03-verify, 03b-help]/' -e 's/^status: blocked$/status: pending/' "$plan_wt/plans/parallel-plan/steps/04-close.md"
git -C "$plan_wt" add plans/parallel-plan/steps
git -C "$plan_wt" commit -q -m "plan(parallel-plan): add 03b-help before 04-close" -m "Reason: the closing gate found no web.help route. The closing gate does not change."
git -C "$plan_wt" log -1 --format='amendment commit: %H'
```

<!-- expect: amend -->
```text
amendment commit:
```

### 5. Validate the graph and look at the stale step

<!-- run: validate -->
```bash
python3 scripts/check_plan.py "$plan_wt"
python3 -I lib/pick_step.py explain "$plan_wt/plans/parallel-plan" --max 2
./ralph-looper --repo "$demo" --plan parallel-plan --reconcile-status 04-close
```

<!-- expect: validate -->
```text
04-close=waiting
"selected": [
"03b-help"
verdict: amended the plan changed depends_on after the step started; dependency not done: 03b-help
attempts: 1
```

Reconciliation is too early until the repair is done. The refusal changes nothing:

<!-- run: early exit=11 -->
```bash
./ralph-looper --repo "$demo" --plan parallel-plan --reconcile 04-close --plan-head "$(git -C "$plan_wt" rev-parse HEAD)" --reason "too early"
```

<!-- expect: early -->
```text
reconcile: REFUSED: dependency not done: 03b-help
```

### 6. Resume

The driver runs the repair. It does not start the stale step.

<!-- run: resume exit=11 -->
```bash
./ralph-looper --repo "$demo" --plan parallel-plan --jobs 2
```

<!-- expect: resume -->
```text
AMENDED STEP 04-close
batch 1: 03b-help
result: 03b-help done
WAITING FOR AMENDMENT RECONCILIATION: 04-close
```

### 7. Reconcile and run the closing gate again

Review the plan head first. Then give that exact commit to the driver.

<!-- run: reconcile -->
```bash
head="$(git -C "$demo" rev-parse plan/parallel-plan)"
git -C "$demo" log --oneline -4 "$head"
./ralph-looper --repo "$demo" --plan parallel-plan --reconcile 04-close --plan-head "$head" --reason "03b-help adds web.help; check the closing gate again" --verify-only
```

<!-- expect: reconcile -->
```text
reconcile: reconciled 04-close
verifying step 04-close (reconciled work, no worker)
result: 04-close done (gate passed, merged into plan/parallel-plan)
```

<!-- run: finish -->
```bash
./ralph-looper --repo "$demo" --plan parallel-plan --jobs 2
```

<!-- expect: finish -->
```text
ALL STEPS DONE
```

Delete `../parallel-demo` and `$RALPH_WORK/parallel-demo` when you finish.

## After a checkpoint fails

The target declares a regression level and `regression_every: 2` in `loop.yaml`. The step `02-b` passes its own gate and breaks the plan head. The checkpoint after the second merge finds it. All steps are `script` steps, so the example needs no model. `../ckpt-demo` and its runtime directory must not exist.

<!-- run: ckpt-setup -->
```bash
ck=../ckpt-demo
mkdir -p "$ck/plans/ckpt/steps"
git -C "$ck" init -q -b main
cat > "$ck/test-levels.toml" <<'EOF'
schema_version = 1

[levels.regression]
commands = ["test ! -e broken.flag"]
timeout_minutes = 1

[levels.full]
commands = ["test ! -e broken.flag"]
timeout_minutes = 1
EOF
echo "# goal" > "$ck/plans/ckpt/goal.md"
printf -- '---\ngist: "Read me when: you run the checkpoint example"\n---\n# plan\n' > "$ck/plans/ckpt/plan.md"
printf 'regression_every: 2\ngate_shell: bash\n' > "$ck/plans/ckpt/loop.yaml"
step() {  # id, depends_on, touches, run, gate
  printf -- '---\nid: %s\nstatus: pending\ndepends_on: [%s]\ntouches:\n%s\nlane: none\nagent: script\nrun: %s\ngate: %s\nclaimed_by: ""\nclaimed_at: ""\nevidence: ""\n---\n\n# %s\n' \
    "$1" "$2" "$3" "$4" "$5" "$1" > "$ck/plans/ckpt/steps/$1.md"
}
step 01-a "" "  - a.txt" "echo a > a.txt" "test -f a.txt"
step 02-b "01-a" "  - b.txt
  - broken.flag" "echo b > b.txt && touch broken.flag" "test -f b.txt"
step 03-c "02-b" "  - c.txt" "echo c > c.txt" "test -f c.txt"
git -C "$ck" add -A
git -C "$ck" commit -q -m "scratch: checkpoint example"
```

### 1. Launch: the checkpoint fails

The gate of `02-b` passes, because it proves only `b.txt`. The checkpoint runs the regression level on the plan head and finds `broken.flag`. The driver runs the level on each merge since the last fresh record. It names the first merge that fails. It starts no worker and counts no attempt.

<!-- run: ckpt-launch exit=13 -->
```bash
./ralph-looper --repo ../ckpt-demo --plan ckpt --jobs 1
```

<!-- expect: ckpt-launch -->
```text
batch 1: 01-a
batch 2: 02-b
CHECKPOINT FAILED: regression at
first failing merge: 02-b
CHECKPOINT: no worker started
```

### 2. Add a repair step

Read the log of the checkpoint and the evidence. Then add a narrow step on the plan branch while no driver runs. The step removes the flag. It is a dependency of `03-c`. The level does not change.

<!-- run: ckpt-repair -->
```bash
ck=../ckpt-demo
work="$RALPH_WORK/ckpt-demo/ckpt"
plan_wt="$work/worktrees/_plan"
ls "$work"/logs/checkpoint-regression-*.out
cat > "$plan_wt/plans/ckpt/steps/02b-fix.md" <<'EOF'
---
id: 02b-fix
status: pending
depends_on: [02-b]
touches:
  - broken.flag
lane: none
agent: script
run: rm broken.flag
gate: test ! -e broken.flag
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Remove the flag that 02-b left

Finding: the regression checkpoint failed at 02-b. The step removes `broken.flag`.
EOF
sed -i 's/^depends_on: \[02-b\]$/depends_on: [02-b, 02b-fix]/' "$plan_wt/plans/ckpt/steps/03-c.md"
git -C "$plan_wt" add plans/ckpt/steps
git -C "$plan_wt" commit -q -m "plan(ckpt): add 02b-fix before 03-c" -m "Reason: the regression checkpoint failed at 02-b. The level does not change."
git -C "$plan_wt" log -1 --format='repair commit: %H'
```

<!-- expect: ckpt-repair -->
```text
logs/checkpoint-regression-
repair commit:
```

### 3. Resume: the run finishes with acceptance

The repair is a plan change and no step merged since the failure, so the driver lets it run first. The checkpoint runs again after the next merge and passes. After all steps are done, the driver runs the full level on the plan head and prints `ACCEPTED`.

<!-- run: ckpt-finish -->
```bash
./ralph-looper --repo ../ckpt-demo --plan ckpt --jobs 1
```

<!-- expect: ckpt-finish -->
```text
result: 02b-fix done
CHECKPOINT PASSED: regression at
result: 03-c done
ALL STEPS DONE
ACCEPTED: full at
```

Delete `../ckpt-demo` and `$RALPH_WORK/ckpt-demo` when you finish.

## Unattended: one step waits, other work continues

An operator step does not stop disjoint work. `../wait-demo` and its runtime directory must not exist.

<!-- run: wait-setup -->
```bash
git clone -q . ../wait-demo
git -C ../wait-demo mv docs/examples/parallel-plan plans/parallel-plan
git -C ../wait-demo rm -q test-levels.toml
cat > ../wait-demo/plans/parallel-plan/steps/00a-approve.md <<'EOF'
---
id: 00a-approve
status: pending
depends_on: []
touches:
  - plans/parallel-plan/approved.txt
lane: none
agent: operator
gate: test -f plans/parallel-plan/approved.txt
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Approve

The operator commits `approved.txt` on the plan branch.
EOF
git -C ../wait-demo add plans
git -C ../wait-demo commit -q -m "scratch: install the example plan"
```

<!-- run: wait-launch exit=12 -->
```bash
./ralph-looper --repo ../wait-demo --plan parallel-plan --jobs 2 --on-limit handoff
```

<!-- expect: wait-launch -->
```text
batch 1: 00a-approve 01-api
waiting for operator: 00a-approve
batch 2: 02-web
batch 3: 03-verify
WAITING FOR OPERATOR: 00a-approve
```

The operator does the action and resumes:

<!-- run: wait-resume -->
```bash
wait_wt="$RALPH_WORK/wait-demo/parallel-plan/worktrees/_plan"
echo approved > "$wait_wt/plans/parallel-plan/approved.txt"
git -C "$wait_wt" add plans/parallel-plan/approved.txt
git -C "$wait_wt" commit -q -m "operator: approve"
./ralph-looper --repo ../wait-demo --plan parallel-plan --jobs 2
```

<!-- expect: wait-resume -->
```text
result: 00a-approve done (operator gate passed
ALL STEPS DONE
```

## Optional fresh review and gated repair

The operator controls this local cycle. It does not launch a reviewer or publish a PR. Keep the review record and evidence in the work directory. Use a clean, fixed candidate. Give a fresh reviewer a read-only packet with the full base and head commit IDs, the goal and acceptance criteria, the applicable repository rules, the changed files and diff, required checks, and prior decisions and evidence. Include how to reproduce each check and what is out of scope. After adoption, include the shared review skill. Tell the reviewer to report findings with severity, requirement, location, scenario, consequence, repair, verification and evidence. Record examined files and paths, check results including skips, and remaining risk. A missing rule or revision makes the input packet incomplete. Do not start the review until it is complete.

For a PR, the operator fetches the exact base and head and checks both commit IDs before making the packet and again before publication. If host review threads are imported, read every page. Record the page coverage and any error. An incomplete collection stays visible and cannot support a claim that all threads were reviewed. Use the existing open and merge steps separately if the review happens after PR creation.

For a local review, set `BASE_REF` and `HEAD_REF` to the refs the operator selected. Run this in the target checkout, with `RALPH_WORK` set to an existing directory outside the checkout. The file list and diff use repository-relative paths. Put the real contract and required checks in the named files before you make the packet read-only. Add any other applicable rules and source files at their repository-relative paths. Give this directory to the fresh reviewer through the selected host's read-only input mechanism. Check the host's actual isolation before relying on it.

```bash
set -e
BASE_REF=main
HEAD_REF=HEAD
base=$(git rev-parse --verify "${BASE_REF}^{commit}")
head=$(git rev-parse --verify "${HEAD_REF}^{commit}")
packet=$(mktemp -d "${RALPH_WORK:?Set RALPH_WORK outside the checkout}/review-packet.XXXXXXXX")
printf '%s\n' "$base" > "$packet/base"
printf '%s\n' "$head" > "$packet/head"
git show "$head:AGENTS.md" > "$packet/rules.md"
git diff "$base" "$head" > "$packet/diff.patch"
git diff --name-only "$base" "$head" > "$packet/files.txt"
printf '%s\n' 'Replace with the goal, acceptance criteria and scope.' > "$packet/contract.txt"
printf '%s\n' 'Replace with required checks and commands.' > "$packet/checks.txt"
printf 'Complete packet: %s\n' "$packet"
```

Edit the packet in the same shell. Then make it read-only and supply it:

```bash
chmod -R a-w "$packet"
printf 'Supply read-only packet: %s\n' "$packet"
```

`python3 lib/review_cycle.py` records JSON events; it does not verify the truth of their evidence. Supply each event in a JSON file with `--input`, without a `type` field. Use `init`, `reserve`, `complete`, `decide` and `repair` in that order. `status RECORD --base FULL_BASE --head FULL_HEAD` reports the outcome and exits 0 only for `ready`. The reservation fixes the revision, contract, checks and budget. The complete packet records the result. Decide each finding, with reasons and evidence. For an accepted critical or major finding, amend the plan with a scoped repair and preserve its gate. Run the normal driver, record the passing gate and exact new revision, and reserve a fresh independent review. The prior review cannot clear a changed candidate. A repeated claim needs new evidence. A confirmation needs evidence from the new candidate. A stopped process can resume from the record; inspect a stale lock before removing it. The owner controls paid launches, budget and publication.

The following executable example uses the preceding scratch plan, fake reviewers and a script repair. It exercises the public CLI in separate processes, including a restart before the second review. It checks the incomplete input diagnostic, the original failing gate, the decision, the driver-verified repair and closing gate, stale status, rejection of an unsupported repeated claim, and the new review. It creates and removes scratch repositories and makes no model or network calls. The [test source](../tests/test_runbook.py) defines the JSON events and is the copyable replay entry point:

```bash
RUNBOOK_DRIVER=bash python3 tests/test_runbook.py Runbook.test_review_repair_replay
RUNBOOK_DRIVER=pwsh python3 tests/test_runbook.py Runbook.test_review_repair_replay
```

Both commands run from this repository in Bash. The second needs `pwsh` on `PATH` and fails if it is missing. It runs the same scenario through the PowerShell driver. The ordinary runbook gate uses Bash by default and does not claim a PowerShell result. The fake reviewer receives the rules, revision, contract, files and check list in the fixture. No actual reviewer host lifecycle is exercised. For a real review, retain the packet, output, decisions, gate log and any skipped checks with the exact revisions.

## Fresh-context handoff

A new orchestrator has no chat history. It reads, in this order: `AGENTS.md`, `goal.md`, `plan.md`, the step files on the plan branch, `driver.out`, the gate log and `--reconcile-status` of each retained step. Record a handoff note in the plan folder or the step file when a decision is open:

```text
Plan head: <full SHA>
Failing command: python3 -I plans/<plan>/tools/<check> (exit 1)
First failing phase: gate of <step>
Saved work: branch step/<plan>/<step> at <SHA>; evidence copy: <file name in the work directory>
Amendments: <full SHA>, reason: <one line>
Next verification: reconcile <step> with --verify-only after <dependency> is done
Open decision: <none, or the owner question>
```

Write file names relative to the work directory. Do not write personal paths.

## Owner-only decision: a changed acceptance criterion

Suppose that nobody can supply `web.help` and a worker proposes to remove it from the closing gate. This changes what "done" means. The orchestrator does not do it. The orchestrator asks the owner, keeps the step stopped and continues independent steps.

```text
Question: may 04-close stop requiring web.help?
Evidence: gate log, plan head <SHA>
Effect: users have no help route in this release
Options: (a) keep the criterion and add the repair, (b) change the criterion
Decision: <owner answer, date>
Amendment commit: <full SHA>, reason: <one line>
```

After approval, amend the plan, record the reason and the exact commit, and reconcile. Report a replaced or skipped gate with its disposition.

## Fan-out children have more rules

A child plan of a [fan-out](fanout.md) is audited by its parent. The rules for one repository are not sufficient.

| Change | Rule |
| --- | --- |
| Seed or plan change during a run | Commit it on `plan/<child_plan>`, files under `plans/<child_plan>/` only. Record it with `fanout.py amend` before `--reconcile`. Reconciliation refuses an unrecorded change. |
| New child steps | `fanout.py verify` requires the same step files as the seed. Do not append a step. Use a separately verified follow-up plan. |
| Fix after the run is done | `fanout.py followup`: one commit at a time, no change under `plans/<child_plan>/`. |
| Publication | The operator publishes through the review process of the repository, then runs `fanout.py published`. A squash merge needs other proof, as in the [rollout](../plans/archive/run-reliability/rollout.md#publish-and-verify). |

## Actions for the operator only

Push, publication, pull request merges, settings, credentials, `fanout.py provision` and `run`, and `ralph-pusher` stay with the operator. An amendment cannot move one of these to an agent.

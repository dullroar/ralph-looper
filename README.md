# ralph-looper

Runs the steps of a plan with a coding agent. It stops and restarts safely, and it works with more than one agent.

- **Restartable.** Kill it at any time (crash, no token budget). Run it again. It continues. You can change the agent between runs.
- **Parallel.** Each step runs in its own Git worktree and branch. `--jobs N` runs steps at the same time when `depends_on` and `touches` allow it.
- **Agent agnostic.** `claude`, `codex`, `copilot` and `local` work. Set `AGENT_CMD` to use any other command.
- **Honest verification.** The driver runs the `gate` command of each step. It does not trust the agent.
- **Usage report.** After each step, `driver.out` has a usage block: model (requested and reported), effort, time, tokens, cost. It never has the prompt. The same data goes to `ledger.jsonl`.
- **Nothing extra in your repository.** Logs, ledger, locks and worktrees are in `~/repo-work/<repo>/<plan>/` (`%USERPROFILE%\repo-work\...` on Windows). Set `RALPH_WORK` to change the base directory.

## How it works

### Who runs whom

A stronger reader directs cheaper workers, and a script checks all of them. The driver is a script. It uses no model.

```mermaid
flowchart TD
    owner["Owner<br/>goal, acceptance criteria, budget"]
    orch["Orchestrator<br/>a person, or a high-capability model session"]
    driver["Driver: ralph-looper<br/>a script, no model"]
    subgraph step["One step, in its own Git worktree and branch"]
        worker["Worker<br/>a mid-tier model: claude, codex, copilot or local<br/>(or a script, or the operator)"]
        gate["Gate<br/>the test command of the step"]
    end
    plan[("Plan branch plan/NAME<br/>goal, plan, step files, merged work")]
    work[("Work directory, outside Git<br/>logs, usage ledger, locks, worktrees")]
    owner -->|"approves the plan"| orch
    orch -->|"writes and amends steps"| plan
    orch -->|"starts, pauses, reconciles"| driver
    orch -->|"reads failures"| work
    driver -->|"picks ready steps"| plan
    driver -->|"starts with one prompt, no chat history"| worker
    worker -->|"runs"| gate
    driver -->|"runs again: it does not trust the worker"| gate
    driver -->|"merges a verified step"| plan
    driver -->|"writes records"| work
```

The model of each worker comes from `loop.yaml` (`<agent>_model_<standard|light>`). A step can name its own executor. See [Step routing](#step-routing).

### One step, from pick to merge

```mermaid
flowchart TD
    pre{"Plan checker of the target<br/>passes on the plan commit?"}
    pre -->|no| stop["Stop, exit 11<br/>no worker starts"]
    pre -->|yes| pick["Pick ready steps<br/>depends_on, touches, lane, jobs"]
    pick --> run["Worker does the step in its worktree<br/>and runs the gate"]
    run --> checks["Driver checks, in this order:<br/>1. gate, touches and route are unchanged in the step file<br/>2. the driver runs the gate itself<br/>3. all changed files are inside touches<br/>4. the secret guard is clean"]
    checks --> ok{"All pass?"}
    ok -->|yes| owed{"Does the step owe a broader level?<br/>escalate rule, test_level, new declaration"}
    owed -->|"yes: run it before the merge"| lvl{"Level passes?"}
    owed -->|no| merge
    lvl -->|yes| merge["Commit, merge into plan/NAME,<br/>record the outcome"]
    merge --> pick
    lvl -->|no| fail
    ok -->|no| fail["Attempt failed"]
    fail --> stop{"Can a retry help?<br/>lib/retry.py stop rules"}
    stop -->|"no"| esc["Step blocked at once<br/>NEEDS ORCHESTRATOR: step: reason"]
    stop -->|yes| limit{"max_attempts<br/>reached?"}
    limit -->|no| again["Next batch: a worker continues<br/>in the same worktree"]
    again --> run
    limit -->|yes| blocked["Step blocked<br/>the orchestrator decides"]
```

Steps of one batch run at the same time, each in its own worktree. The next batch starts when all steps of the batch finish.

### Between batches and at the end

The driver checks the plan head between batches, with no worker running. When all steps are done, it accepts the plan head. A target declares its levels in [`test-levels.toml`](docs/test-levels.md). A target without the file runs as before.

```mermaid
flowchart TD
    batch["A batch finishes<br/>steps merged into plan/NAME"] --> due{"Checkpoint due?<br/>regression_every merges,<br/>or a step ran its level beside peers"}
    due -->|no| more
    due -->|yes| cp["Run the regression level<br/>on the plan head"]
    cp --> cpok{"Pass?"}
    cpok -->|yes| more{"More steps?"}
    cpok -->|no| bis["Run the level on each merge<br/>name the first failing merge"]
    bis --> x13["CHECKPOINT FAILED, exit 13<br/>no worker, no attempt<br/>the orchestrator adds a repair step"]
    more -->|yes| next["Next batch"]
    more -->|no| acc{"Fresh acceptance record<br/>for this tree?"}
    acc -->|yes| done["ACCEPTED, exit 0"]
    acc -->|no| full["Run the full level<br/>and compare the test IDs"]
    full --> fok{"Pass?"}
    fok -->|yes| done
    fok -->|no| af["ACCEPTANCE FAILED, exit 13"]
```

Each check writes a record to `evidence.jsonl`. A record names the tree, the command and the result, so a pass for one candidate is never used for another. Hosted CI on the pull request head stays the release gate.

### Test levels in short

| Level | What it proves | Where it runs |
| --- | --- | --- |
| Focused | The change of one step. | The `gate` of the step. |
| Regression | No break between steps. | Before the merge of a step that changes a sensitive path, and at a checkpoint. |
| Full | The canonical suite of the target. | Acceptance of the plan head. |

### One plan across many repositories

A parent plan can send a child plan to each target repository. Each child is a full loop of its own: its own driver, workers, gates and plan branch. The operator runs the fan-out tool and publishes the results. See [docs/fanout.md](docs/fanout.md).

```mermaid
flowchart TD
    people["Orchestrator and operator"]
    subgraph parent["Parent repository"]
        pd["Parent driver"]
        pw["Parent workers<br/>write and test the seed (the child plan)"]
        fan["lib/fanout.py<br/>one wave of targets at a time"]
    end
    subgraph ta["Target repository A"]
        ad["Child driver"] --> aw["Workers"] --> ag["Gates"]
    end
    subgraph tb["Target repository B"]
        bd["Child driver"] --> bw["Workers"] --> bg["Gates"]
    end
    subgraph tc["Target repository C, and so on"]
        cd["Child driver"] --> cw["Workers"] --> cg["Gates"]
    end
    people -->|"start"| pd
    pd --> pw
    pw -->|"seed"| fan
    people -->|"run a wave"| fan
    fan --> ad & bd & cd
```

The order of one wave:

```mermaid
sequenceDiagram
    participant P as Parent driver
    participant O as Operator
    participant F as lib/fanout.py
    participant C as Child drivers
    participant W as Workers and gates
    participant R as Remotes
    Note over P: Agent steps write and test the seed
    P-->>O: Operator step waits (exit 12)
    O->>F: run one wave (pilot first, then the fleet)
    F->>C: Commit the seed on rollout/CHILD, start one driver for each target
    C->>W: One step at a time: worker, gate, merge
    W-->>C: Verified steps
    C-->>F: Exit code, final commit, digest of the gate logs
    O->>F: verify (needs a fresh acceptance record of the full level for the final commit, and no owed contract check)
    O->>R: Publish each child through the review process of its repository
    O->>F: published
    O->>P: Start the parent again
    Note over P: The gate of the operator step reads the wave records
    Note over P,R: The parent is done only when each target of the inventory has a verified result.
```

## Planners and orchestrators start here

- **Before launch:** the [plan author's guide](docs/planning.md). Trace inputs, set `touches`, run the preflight, preview the batch.
- **After launch:** the [orchestrator guide](docs/orchestration.md). First failure, retry or amendment, handoff, follow-up and owner decisions.

## Use

```bash
ralph-looper --repo ~/repos/my-repo --plan my-plan --agent claude --jobs 2
ralph-looper --repo ~/repos/my-repo --plan my-plan --status
ralph-looper --repo ~/repos/my-repo --plan my-plan --pause    # and --resume
```

A plan follows [repo-template](https://github.com/dullroar/repo-template): `plans/<plan>/goal.md`, `plan.md`, `steps/*.md`. The plan must be committed on the branch you run from. The loop makes the branch `plan/<plan>` and merges finished steps into it. You merge that branch yourself.

Optional `plans/<plan>/loop.yaml` (flat `key: value` lines): `jobs`, `max_attempts`, `step_timeout_minutes`, `gate_timeout_minutes`, `regression_every`, `max_usd`, `max_step_usd`, and `<agent>_model_<standard|light>`, `<agent>_effort_<standard|light>`. A step can set `tier: light` in its front matter.

Exit codes: 0 all done, 3 already running, 10 stopped early, 11 blocked (also an amended or held step, or a failed preflight), 12 waiting for an operator step, 13 a checkpoint, acceptance or `--check` failed (no worker started), 75 usage limit (with `--on-limit handoff`; run again with another agent).

`--evidence` says if the evidence of the plan head is fresh, stale or missing. `--check regression|full` runs a level on the plan head now.

Before it starts a worker, the driver runs the committed `scripts/plan_preflight.py` of the target repository, if there is one. See [automatic target preflight](docs/orchestration.md#automatic-target-preflight).

## Step routing

A step can choose its executor in its front matter. All keys are optional.

- `agent`: `claude`, `codex`, `copilot`, `local`, `script` or `operator`. Empty means the `--agent` value.
- `fallback`: an agent that the driver uses after one failed attempt, or when the `agent` command is not available.
- `run`: the command of a `script` step. The driver runs it in the step worktree, with no model, and then runs the gate.
- `agent: operator`: a human action. The driver starts no agent. It runs the gate. If the gate fails, the step stays `pending` and the driver stops with exit code 12 when nothing else can run. Do the action, then start the driver again.
- `agent: local`: runs `LOCAL_AGENT_CMD`, or `local-coder-agent` from `PATH`. The operator installs this wrapper.

- `test_level`: `regression` or `full`. The level that the step owes before the merge.

The driver reads `gate`, `touches`, `agent`, `fallback`, `run` and `test_level` from the plan branch. It rejects a step that changes them, and a step that changes files outside `touches`.

`ralph-looper --capabilities` prints the features of the driver, one on each line: `step-agent`, `operator-step`, `script-step`, `local-agent`, `gate-from-plan-branch`, `touches-enforced`, `early-stop`, `evidence-records`, `test-levels`, `checkpoints`, `exclusive-checks`. See [docs/routing.md](docs/routing.md) for the details and the routing policy.

## Tools

- `lib/fanout.py`: runs a wave of child plans in other repositories (`ready`, `provision`, `run`, `status`, `verify`, `published`). The operator runs it. See [docs/fanout.md](docs/fanout.md).
- `lib/report.py`: summarizes `ledger.jsonl` by agent, route and model (cost, time, tokens, first-attempt gate pass rate). Run `python3 lib/report.py`. Use it to decide which work a `local` model can do.

## Secrets

No secret may be tracked, committed or pushed. `scripts/secret_guard.py` finds tokens, passwords, private keys and forbidden files. It uses no model and no network. Its output never shows a full secret.

Modes: `--staged` (pre-commit), `--range A..B` and `--new-ref SHA` (pre-push), `--tracked` (all tracked files), `--history` (all history), `--paths FILE...`. Exit code 0 is clean, 1 is findings, 2 is an error.

The guard runs in four places: the pre-commit and pre-push hooks, the driver before each merge, and CI.

Run this in every clone. Hooks are local and Git does not clone them:

```bash
bash scripts/install_hooks.sh
```

Exceptions are rare. An exception needs the owner's review. Do not add one to make a step pass.

- Inline: put `secret-guard: allow <reason>` on the line. The reason is required.
- File: `.secret-guard-allow` has one line for each exception: `<fingerprint>  <path>  <reason>`. Each finding prints its fingerprint.

## Windows (PowerShell 7)

`ralph-looper.ps1` and `ralph-pusher.ps1` have the same behavior and the same work directory layout (`%USERPROFILE%\repo-work`). Parameters are PowerShell style: `-Repo`, `-Plan`, `-Agent`, `-Jobs`, `-Status`, `-Pause`, `-Resume`.
Step gates run with PowerShell by default. For bash gates, set `gate_shell: bash` in `loop.yaml`.
`tests/run-pwsh.sh` tests the PowerShell driver. It runs only where `pwsh` is installed: without `pwsh` it exits 0 and tests nothing. Windows itself is not covered by this statement. Report problems.

## Off-machine backup

Agents and the driver have no credentials and cannot push. Run the pusher yourself, in a second terminal:

```bash
ralph-pusher --repo ~/repos/my-repo --plan my-plan --remote origin   # push every 45 s when branches change
ralph-pusher --repo ~/repos/my-repo --plan my-plan --once            # push now and exit
```

It pushes only `plan/<plan>` and `step/<plan>/*`. It never forces a push and never pushes `main`. After a step merges, it deletes the remote step branch. It does this only when the local branch is gone and the branch tip is already inside `plan/<plan>`, so unmerged work is never deleted. Create `PUSHER-STOP` in the work directory to stop it. The ledger and logs are not pushed (they stay in `~/repo-work`).

## Test

```bash
bash tests/run.sh
bash tests/run-pwsh.sh          # needs pwsh
python3 tests/test_runbook.py   # runs the examples of the orchestrator guide
```

## License

MIT.

## Acknowledgement

Some ideas here were taken from [Ponytail](https://github.com/DietrichGebert/ponytail) with great gratitude.

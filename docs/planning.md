# Plan author's guide

Use this guide before you launch a plan, and after you change its step graph. You need Git, Python 3 and this runner. For executors and driver checks, see [routing.md](routing.md). After the launch, use the [orchestrator guide](orchestration.md). It also shows a [missing generator source](orchestration.md#before-launch-the-planner-finds-a-missing-source) that a planner can find.

## 1. Fill the worksheet

Start with the requested outcome and the acceptance command that proves it. Check whether the current behavior already meets the outcome. If it does, no implementation change is necessary.

Before you fix the scope and gates, trace a real example through the callers, data, outputs and failure paths. Find the source of derived files and the command that makes each one. Check validation, security, accessibility, error handling and protected expectations along the path. Keep them intact.

Choose the smallest complete change in this order:

1. Use existing repository code when it fits.
2. Use standard library or platform features when they fit.
3. Use an installed dependency when it fits.
4. Write the needed change when those options do not fit.

Remove obsolete code only when its callers and contract permit it. Add a dependency or abstraction only for a concrete need. Record the reason for the choice in the plan. Copy this worksheet into your plan notes. Fill one for each step.

```text
Observable result:
Editable source:
Derived files (and the command that makes each):
Callers of what changes:
Test fixtures:
Protected expectations (must not change):
Shared resources (port, database, cache, service, CPU):
Gate command (focused: it proves this change):
Gate shell (bash or pwsh):
Expected run time (gate alone / under load):
Owed level (focused, regression or full; from test-levels.toml and test_level):
Owed level time (alone / under load):
```

Put each file that the step must change in `touches`. This includes derived files and fixtures. Do not put protected expectations in `touches`.

The driver runs gates with bash in `ralph-looper`. In `ralph-looper.ps1` the default shell is `pwsh`. For bash gates there, set `gate_shell: bash` in `plans/<plan>/loop.yaml`.

### Example: a new registry entry and an old count test

A step adds the entry `billing` to a service registry. An earlier test has `assert len(registry) == 2`. The new entry makes this test fail.

| Worksheet line | Value |
| --- | --- |
| Observable result | The lookup of `billing` returns its route. |
| Editable source | The registry source file. |
| Derived files | The generated registry. |
| Callers | The router that reads the registry. |
| Test fixtures | The test that counts the entries. |
| Protected expectations | The existing entries keep their routes. |

Find why the count exists before you decide. Read the test, its name, the commit that added it and the code that depends on the number.

- **Intentional cardinality invariant.** The number is a requirement. For example, a protocol has exactly two roles, or a document or an owner states the limit. A third entry changes the acceptance criteria. Do not change the number in a step. Ask the owner.
- **Incidental fixture setup.** The test used two entries because two existed then. The test checks lookup or order, not the number. Put the test file in `touches`. In the step file, say that the setup may change and name the behavior that must hold: for example, "each earlier key returns the same route".

If you cannot tell which it is, treat it as an invariant and ask.

### Evidence and fresh handoffs

Use step evidence and Resume notes for checks that were skipped when the omission matters to verification or risk. Record the check, reason, remaining risk and next verification. Do not add a separate report for routine success. The driver's gate result remains authoritative.

When delegation is approved, give the new session a handoff with the exact revision, task, source rules, scope, checks and permitted tools. Ask it to confirm the revision and rule sources before work. If the host cannot supply this handoff, use a direct fresh session with the same handoff or record the gap in the evidence. The handoff does not grant new authority.

## 2. Use the example plan

[examples/parallel-plan](examples/parallel-plan/plan.md) has two independent producers (`01-api`, `02-web`) and one verifier (`03-verify`).

- Each producer reads its own CSV source and owns its own fragment. The producers can run together.
- The verifier owns the combined registry. It is the only writer of that file.
- The verifier rejects a duplicate key and a missing producer. The list of producers is in `tools/registry.py`, which no step can change.
- All steps are `script` steps. They need no model.

The step files use paths that start with `plans/parallel-plan/`. Run these commands from the root of a clean checkout of this repository. `../parallel-demo` must not exist.

```bash
git clone -q . ../parallel-demo
git -C ../parallel-demo mv docs/examples/parallel-plan plans/parallel-plan
git -C ../parallel-demo commit -q -m "scratch: install the example plan"
./ralph-looper --repo ../parallel-demo --plan parallel-plan --jobs 2
```

The expected batches are:

```text
ralph-looper: batch 1: 01-api 02-web
ralph-looper: batch 2: 03-verify
ralph-looper: ALL STEPS DONE
```

The driver exits with code 0. The verifier becomes ready only after both producers are `done`.

Note: the `.gitignore` of this repository ignores `out/`. So the driver does not commit the combined registry here. The gate checks it in the step worktree only. In your own plan, make sure that Git does not ignore a file that a step must deliver.

### Make the verifier fail

The main branch of the scratch checkout has no fragments, because the driver merged them into `plan/parallel-plan`. In `../parallel-demo`:

```bash
python3 -I plans/parallel-plan/tools/registry.py fragment api
python3 -I plans/parallel-plan/tools/registry.py build
```

The result is `FAIL missing producer: web` and exit code 1.

Next, add the line `api.users,/users` to `plans/parallel-plan/src/web.csv`. Then run:

```bash
python3 -I plans/parallel-plan/tools/registry.py fragment web
python3 -I plans/parallel-plan/tools/registry.py build
```

The result is `FAIL duplicate key: api.users (api and web)` and exit code 1.

Delete `../parallel-demo` when you finish. The runtime records are in `parallel-demo/parallel-plan` under your `RALPH_WORK` directory (default: `repo-work` in your home directory). Delete them too. If you keep them, a second run uses the old records.

## 3. Dependencies, path overlap and lanes

| Tool | Use it for | What it does |
| --- | --- | --- |
| `depends_on` | Order. One step needs the result of another. | A step is ready only when each dependency is `done`. |
| `touches` | The files that a step writes. | The picker does not start two steps with overlapping paths together. The driver rejects a change outside `touches`. |
| `lane` | A shared resource that is not a file, for example one test database. | The picker does not start two steps with the same lane together. `none` means no lane. |

The picker compares path prefixes and globs conservatively. For example, `src` overlaps `src/a.py`.

A lane limits dispatch. It does not record an order. A repository control can still reject two ready steps in the same lane. `scripts/check_plan.py` (the `plans.graph` check) does this. If a control rejects the pair, add a dependency.

### Unsafe example

```yaml
# 01-api.md
depends_on: []
touches: [registry.json]
gate: python3 scripts/check_context.py
```

```yaml
# 02-web.md
depends_on: []
touches: [registry.json]
gate: python3 scripts/check_context.py
```

The failing pair is `01-api` and `02-web`. Both can be ready at the same time, and both write `registry.json`. The picker starts only one of them. The gate of that step runs the controls, and the controls see two ready steps with one path. So the gate can fail, although the work of the worker is correct.

There are two corrections:

- **Split (preferred when the writes are independent).** Give each producer its own fragment. Let one dependent step combine them, as in the example plan.
- **Order (when the writes are not independent).** Set `depends_on: [01-api]` in `02-web.md`.

### Run the preflight

The preflight comes from [repo-template](https://github.com/dullroar/repo-template), at commit `11adb40`. In a repository that has it:

```bash
python3 scripts/plan_preflight.py plans/<plan>
python3 scripts/plan_preflight.py plans/<plan> --notes
python3 scripts/plan_preflight.py --all
```

Both drivers also run the committed checker automatically before they start a worker. See [automatic target preflight](orchestration.md#automatic-target-preflight). Run it yourself too: you find a conflict before the launch.

It examines all steps that are not `done`, including steps that are not ready yet. For the unsafe example it prints:

```text
plans/<plan>: error: 01-api and 02-web can be ready together while the gate of 01-api runs the controls; touches overlap 'registry.json' / 'registry.json'
  fix: add one of them to depends_on of the other, or order both after 01-api
plans/<plan>: 1 error(s), 0 note(s)
```

- An **error** means that a gate that runs the controls can see the pair. Correct the plan before launch. The preflight finds such a gate by the text `check_context.py` or `deterministic_controls`.
- A **note** means that no such gate can see the pair. It is printed only with `--notes`. The picker still serializes the pair. Decide if this is what you want. If your gate runs the controls through a wrapper script, the preflight cannot know it. Treat the note as an error then.

If you change both gates of the unsafe example to `test -s registry.json`, `--notes` prints:

```text
plans/<plan>: note: 01-api and 02-web can be ready together, but no controls gate can see them; touches overlap 'registry.json' / 'registry.json'
plans/<plan>: 0 error(s), 1 note(s)
```

Exit codes: 0 = no error (notes are allowed), 1 = at least one error, 2 = bad arguments or a step file that it cannot read.

### A checkout without the preflight

If `scripts/plan_preflight.py` is not there, do not record that the preflight passed. Record that the checkout has no checker. Then do these checks:

1. For each pair of steps that are not `done`, find a chain of `depends_on` between them. If there is none, compare their `touches` and `lane` values. Correct each overlap, or record why serial dispatch is acceptable.
2. If the repository has `scripts/check_plan.py`, run `python3 scripts/check_plan.py`. It examines only steps that are ready or in progress. It cannot find a later conflict.
3. Preview the first batch with the picker from the runner checkout: `python3 -I lib/pick_step.py ready <plan-dir> --max <jobs>`. This shows only the first batch.

To add the checker to a repository, copy it from the pinned commit in a reviewed change.

Run the checks again after each change to the step graph.

## 4. Choose the number of jobs

### How elapsed time works

- **Batch barrier.** The driver starts a batch of at most `jobs` steps. It starts the next batch only when all steps of this batch finish. A step that became ready early still waits for the slowest step.
- **Slow gates.** The driver runs the gate after the worker. A worker usually runs the gate too. Count both runs.
- **Child plans.** In a [fan-out](fanout.md), `--jobs` of the fan-out tool sets how many child drivers run. Each child can run several workers. The load on the host is the sum of all of them.

### Worked example

Three steps are ready. The times are examples.

| Step | Worker | Gate alone | Gate under load | Resource |
| --- | --- | --- | --- | --- |
| `01-a` | 10 min | 8 min (CPU-heavy) | 14 min | CPU |
| `02-b` | 12 min | 8 min (CPU-heavy) | 14 min | CPU, test service |
| `03-c` | 5 min | 2 min | 2 min | test service |

`02-b` and `03-c` use one shared service. Give both `lane: test-service`. If the repository controls reject a shared lane, set `depends_on: [02-b]` in `03-c.md`.

"Worker" includes the gate run of the worker. "Gate" is the later run by the driver.

| Choice | Batches | Elapsed time |
| --- | --- | --- |
| `--jobs 1` | a, then b, then c | 18 + 20 + 7 = 45 min |
| `--jobs 2`, if gates did not slow down | a and b, then c | 20 + 7 = 27 min |
| `--jobs 2`, with the load measured | a and b, then c | 26 + 7 = 33 min |
| `--jobs 3` | a and b, then c | no gain: the lane keeps c out of the first batch |

For the loaded case, the example keeps the worker times and changes only the gate times. Real workers can also slow down. Use `--jobs 2`.

### Measure, then set the timeout

1. Run a representative gate alone in a clean worktree. Record the time.
2. Run it again while the expected other gates run in other worktrees. Record the time.
3. Do not run a manual check in a worktree where a driver gate runs. They can collide.
4. Set the gate timeout well above the loaded time. For the example, 14 minutes is near the default of 15 minutes. Choose about 25 minutes.
5. Make sure that the step timeout covers the worker and its own gate run.
6. Set `step_timeout_minutes` from measured worker times, not from a guess. In the recorded runs, 95% of the merged attempts took less than 24 minutes, and the longest took 110 minutes. A timeout of 180 minutes cost 9 hours in one step. Choose a value a little above the longest time that you expect, and split a step that needs more.

```yaml
# plans/<plan>/loop.yaml
jobs: 2
gate_timeout_minutes: 25
step_timeout_minutes: 45
regression_every: 4
```

A gate that reaches the timeout fails the attempt. This does not show that the work is wrong. Read the gate log before you retry.

### The test schedule

A gate must prove the change of its step. Keep this rule. A slow gate is not made shorter by removal of checks that prove the result. It is made shorter by a place for each check: the right level, at the right time. The levels are declared in [test-levels.toml](test-levels.md).

| What | Where it belongs |
| --- | --- |
| The tests of the files that the step changes, and the check of the step output | The gate of the step (focused). |
| A broader suite, for a step that changes a shared fixture, test discovery, a security control or test infrastructure | The owed level. The driver runs it before the merge, from an `escalate` rule of `test-levels.toml`. |
| A break that two steps cause together | The regression checkpoint between batches. |
| The canonical full suite | Acceptance on the frozen plan head. Hosted CI on the pull request head stays the release gate. |

**When to set `test_level`.** The `escalate` rules cover the sensitive paths. Set `test_level: regression` or `test_level: full` in a step file when the rules do not see the risk, for example a step that changes a behavior that many tests use. A lower `test_level` than the rule never lowers the result. The driver reads `test_level` from the plan commit, so a worker cannot change it.

**How to choose `regression_every`.** The key is in `loop.yaml`. `0` (default) means no checkpoint by count. A value N runs the regression level after N merged steps. A failure at a checkpoint is found for the first failing merge, but each merge before it adds cost to the search. Start with `1` or `2` for a plan with risky steps, and with `4` when the steps are small and the regression level takes minutes. Keep it small until a pilot gives a failure rate. Choose a value so that the checkpoint time is small against the batch time.

**Why a timed suite does not belong in a parallel gate.** A suite that measures time or starts drivers is sensitive to load. Run beside other gates, it fails without a defect. Declare such a level with `exclusive = true`. The driver then runs it under one lock for the host, and it refuses to start a run with more than one job when a step gate contains an exclusive command. Put the exclusive suite in the owed level, in a checkpoint or in acceptance, and keep the gate focused. Record the time alone and under load in the worksheet.

A step with a narrow gate and a focused schedule is cheap. Keep the full integration check in the acceptance run, not in each gate.

## 5. Use a script route for mechanical work

Use `agent: script` when a command does the whole job and an independent gate can check the output. "Independent" means that the gate examines the result. The exit code of the `run` command is not enough.

```yaml
agent: script
run: python3 -I plans/parallel-plan/tools/registry.py fragment api
gate: python3 -I plans/parallel-plan/tools/registry.py check-fragment api
```

A script step uses no model and no tokens. See [routing.md](routing.md#script).

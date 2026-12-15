# Agent contract

This repository is `ralph-looper`. It is a tool that runs the steps of a plan with a coding agent (Claude Code, Codex, GitHub Copilot). It works for any repository that follows the `repo-template` layout.

Planners and orchestrators: read `docs/planning.md` before a launch and `docs/orchestration.md` after a failure, wait or new finding. Workers do not need them for a step. An orchestrator does not change acceptance criteria, authority or budget: the owner does. Operator actions stay with the operator.

Files:

- `lib/resume_step.py`: checks retained step worktrees and reconciles an amended step. `lib/target_preflight.py`: runs the plan checker of the target before dispatch.
- `tests/test_runbook.py`: runs the examples of `docs/orchestration.md`.
- `test-levels.toml`: the test levels of this repository. `lib/levels.py`: reads and checks the declaration and decides the owed level. See `docs/test-levels.md`.
- `lib/checkpoint.py`: runs the owed level, the regression checkpoints, acceptance and `--check`. `lib/contracts.py`: owed and discharged contract checks.
- `lib/evidence.py`: writes evidence records and decides if they are fresh. `lib/retry.py`: decides if a retry can help. `lib/suite_ids.py`: reads test IDs from a test report.
- `ralph-looper`: the driver script (bash). `ralph-looper.ps1`: the same driver for PowerShell 7 (Windows).
- `ralph-pusher` and `ralph-pusher.ps1`: push the plan and step branches to a remote for off-machine backup. The user runs them, with the user's credentials. Agents never run them.
- Keep the bash and PowerShell versions equal in behavior. Change both in the same commit.
- `lib/pick_step.py`: reads step files and picks ready steps.
- `lib/usage.py`: reads the agent output, writes the usage ledger and prints the usage block.
- `lib/fanout.py`: runs a wave of child plans in other repositories. The operator runs it. Agents never run `provision` or `run`.
- `lib/report.py`: summarizes the usage ledger by agent, route and model.
- `scripts/check_records.py`: checks TSV records (for gates).
- `scripts/secret_guard.py`: finds secrets and forbidden files in staged blobs, commit ranges, tracked files and history.
- `scripts/install_hooks.sh`: installs the pre-commit and pre-push hooks of the secret guard. Run it in every clone.
- `tests/run-pwsh.sh`: tests the PowerShell driver. It runs only where `pwsh` is installed.
- `lib/agents.sh`: the command line for each agent. `lib/PROMPT.md`: the prompt for one step.
- `tests/run.sh`: end-to-end test with a fake agent, including `kill -9` and restart. Run it after any change to the driver.

<!-- BEGIN SHARED IMPLEMENTATION RULE -->
## Implementation rule

Before planning or changing code, confirm the need and trace the callers and data. Choose a solution in this order: existing repository code, standard library or platform features, installed dependencies, then a small complete implementation. Justify each new dependency, abstraction or option with a current requirement. Remove obsolete code when the contract permits it. Preserve security, accessibility, validation, error handling, correctness and effective tests.
<!-- END SHARED IMPLEMENTATION RULE -->

## Standing rules

1. **No private data in tracked files.** Never put PII, secrets, keys, tokens, passwords, personal paths or private host names in a file that Git tracks. This includes memory, plans, docs, logs and examples. Use placeholders. Keep working files outside the repository (see `~/repo-work` below).
2. **Start all work on a branch.** Never commit to `main` directly. This applies in a Git worktree too. A worktree does not replace a branch: create the branch first, or create the worktree with a new branch (`git worktree add -b <branch> <path>`).
3. **Write documents in Simplified Technical English** (ASD-STE100), or close to it. Use short sentences, one idea in each, active voice, simple words and consistent terms. The readers are technical and worldwide. Many do not read English as a first language. This rule applies to all Markdown and other English text.
4. **Do not push, publish or force-push** without authorization from the user. When the user says "PR it" or runs `/prit`, that is authorization to push the current branch, open a PR, merge it and delete the merged branch (see `docs/prit.md`). It does not cover other branches, force-push or a new remote.
5. Secrets are never tracked, committed or pushed. The guard runs in the pre-commit and pre-push hooks, in the driver before each merge, and in CI. Do not add an exception to make a step pass. An exception needs the owner's review.
6. The driver checks the gate and `touches` from the plan branch. Do not edit them in a step.
7. CI runs the controls in all cases. Do not change the controls, the pin, `controls.toml` or the workflows to make an unrelated task pass.
8. User instructions come first. If sources conflict, use this order: user, this file, the named plan, `docs/`, `memory/`, code and tests, old notes.

## Directory structure (from repo-template)

Every repository has these directories. Add other directories when the project needs them.

| Path | Purpose | Index |
| --- | --- | --- |
| `docs/` | Documents for humans: design, references, guides. | `docs/README.md` (edit by hand) |
| `memory/` | Facts for agents that cost time to find. One file for each fact. | `memory/AGENTS.md` (generated) |
| `plans/` | Work plans. One folder for each plan. | `plans/AGENTS.md` (generated) |
| `scripts/` | Scripts for agents and CI: run, test, debug, build. | `scripts/AGENTS.md` (generated) |

### How to load context

1. Read this file.
2. Read `memory/AGENTS.md`, `plans/AGENTS.md` and `scripts/AGENTS.md`.
3. Open only the files whose "Read me when" or "Run me when" line matches your task.
4. Stop when you know the decision, the files, the limits and how to verify.

### memory/

- One memory in one file. Several agents can write at the same time without a lock.
- Edit the file that exists for a topic. Do not add a second file for the same topic.
- Each file starts with front matter that has a `gist` key:

  ```yaml
  ---
  gist: "Read me when: <the situation in which an agent needs this file>"
  ---
  ```

- Never write PII, secrets or personal paths in a memory.
- `memory/AGENTS.md` is generated. Do not edit the part between the markers.

### plans/

- A plan is a folder `plans/<plan-name>/`. Copy `plans/for-each-plan/` from [repo-template](https://github.com/dullroar/repo-template) to start one.
- `goal.md`: the goal, and the Ralph loop prompt near the top.
- `plan.md`: the high-level plan. It has a `gist` front-matter key.
- `steps/`: one Markdown file for each step. A step is small enough for a small model or agent to implement, test and verify alone.
- A step file has front matter: `id`, `status`, `depends_on`, `touches`, `lane`, `gate`. A step is done only when its `evidence` is recorded.
- Run each plan in its own Git worktree. Give each step its own worktree and branch where steps can run in parallel. Steps that run at the same time must not touch the same files.
- The plan must work if an agent stops at any time (for example, no token budget). Another agent must be able to continue from the files in the repository alone. Record progress in the step files, not in chat.
- Runtime output (logs, usage records, locks) goes outside the repository: `~/repo-work/<repo>/<plan>/` (`%USERPROFILE%\repo-work\<repo>\<plan>\` on Windows). Never track it.
- `plans/AGENTS.md` is generated.

### scripts/

- Scripts are deterministic. They are for agents and CI. CI scripts start here.
- Each script starts with a comment block that contains a line `Run me when: <situation>`.
- `scripts/AGENTS.md` is generated from those lines.

### Generated indexes

Run `python3 scripts/build_indexes.py` after any change to a memory, a plan or a script. CI runs the same script with `--check` and fails if an index is stale. Run `python3 scripts/check_context.py` to run all checks.

## Validation

Run the smallest check that proves your change. For any change to Markdown, memory, plans or scripts, run `python3 scripts/check_context.py`.

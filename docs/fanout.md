# Fan-out tool: run child plans in other repositories

`lib/fanout.py` sends one wave of child plans from a parent plan to other repositories. It replaces the two plan-local launchers in `plans/archive/ralphify-repositories/` and `plans/archive/sharpen-mcp-suite/`. It uses the Python standard library only.

The operator runs this tool. Agents do not run `provision` or `run`.

## What the tool does not do

- It does not push, force or change a remote. It does not change a GitHub setting.
- It does not change the base branch or the current branch of a checkout.
- It does not pass credentials or parent settings (budgets, models) to the children. Only the variables that you name with `--child-env KEY` go to the children.
- It does not write prompts, tokens or local paths into tracked files.

## Setup

Export two variables. Both must be absolute paths without links.

| Variable | Meaning |
| --- | --- |
| `REPOS_ROOT` | The parent directory of the canonical checkouts. Each target is a direct child of this directory. |
| `RALPH_WORK` | The runtime root. It must be outside all Git checkouts and must not overlap `REPOS_ROOT`. |

The tool keeps its state in `$RALPH_WORK/fanout/<parent-plan>/<wave>/`:

| Path | Content |
| --- | --- |
| `targets/<repo>.json` | The record of one target: identity, base SHA, seed digest, seed commit, worktree, run result. |
| `worktrees/<repo>/` | The linked worktree on `rollout/<child_plan>`. The directory has the repository name, so the driver uses `$RALPH_WORK/<repo>/<child_plan>/`. |
| `logs/<repo>.out` | The driver output for that target. |
| `wave.lock` | One lock for each wave. `provision` and `run` hold it. |

The tool writes each record atomically. You can stop it at any time and start it again.

## Wave manifest

A parent plan has one file for each wave: `plans/<parent-plan>/waves/<wave>.tsv`. The file is UTF-8 text with tab-separated columns. The first row that is not a comment is the header. Lines that start with `#` are comments.

| Column | Meaning |
| --- | --- |
| `repo` | The repository directory name. It must be a direct child of `$REPOS_ROOT`. |
| `base` | The base branch in that repository. |
| `child_plan` | The plan name in the target. |
| `mode` | `seed`: copy `source` into `plans/<child_plan>/` and commit it. `pinned`: the plan is already committed at commit `source`. |
| `source` | For `seed`, a directory relative to the parent plan directory. For `pinned`, a full commit SHA. |
| `run` | `yes`: run the driver. `no`: provision only. The operator runs the plan later. |

Example:

```text
# Wave 1 of the controls rollout.
repo	base	child_plan	mode	source	run
example-api	main	controls	seed	seeds/controls	yes
example-cli	master	controls	pinned	0123456789abcdef0123456789abcdef01234567	no
```

A repository can occur only once in a wave.

## Commands

Each command takes `--plan-dir DIR` (the parent plan directory) and `--wave NAME`.

```bash
python3 lib/fanout.py ready     --plan-dir plans/<parent-plan> --wave <wave>
python3 lib/fanout.py provision --plan-dir plans/<parent-plan> --wave <wave>
python3 lib/fanout.py run       --plan-dir plans/<parent-plan> --wave <wave> \
  --agent claude --jobs 3 [--runner PATH] [--child-env KEY ...]
python3 lib/fanout.py status    --plan-dir plans/<parent-plan> --wave <wave>
python3 lib/fanout.py verify    --plan-dir plans/<parent-plan> --wave <wave>
python3 lib/fanout.py published --plan-dir plans/<parent-plan> --wave <wave>
```

### ready

Read only. For each target, the tool checks that:

- the target is a clean canonical checkout under `$REPOS_ROOT`. The checkout owns its Git directory, and no other target has the same Git directory.
- the base branch exists.
- no branch or worktree for the child plan exists without a record.
- a recorded target has the same base SHA and the same seed digest.
- the seed passes the target's `scripts/check_plan.py`, if the target has one. The tool copies the base and the seed into a temporary directory and runs the checker there.
- the driver can list a ready child step.

The tool prints one line for each target. It exits nonzero if one target fails.

### provision

The tool creates the branch `rollout/<child_plan>` from `base` in a linked worktree. For `seed`, it copies the seed and commits only the seed files. For `pinned`, the branch starts at the pinned commit. The tool records the identity, the base SHA, the seed digest, the seed commit and the worktree.

The tool refuses:

- an unknown repository or a path that is not the canonical checkout (for example, a link).
- a dirty checkout.
- an existing branch or worktree without a record.
- a base that advanced after provisioning.
- a seed that changed after provisioning.

`provision` is safe to run again. It continues a provisioning that stopped.

### run

The tool provisions each target if necessary. Then it runs the driver for each `run=yes` target in a pool of `--jobs` processes. It passes `--agent` and `--on-limit handoff` to the driver. It uses the driver next to `lib/` unless you give `--runner PATH`.

The tool records the exit code, the final plan SHA, a digest of the gate logs and the elapsed time. A stopped or blocked target does not stop the others. A target that is done is verified again and is not run again. The tool does not start a target whose driver lock is still held.

Record status values:

| Status | Meaning |
| --- | --- |
| `provisioned` | The seed is committed. The driver did not run yet. |
| `running` | The driver started. If no driver holds the lock, the next `run` starts it again. |
| `done` | The driver exited 0 and the result passed the checks of `verify`. |
| `limit` | The agent hit a usage limit (driver exit 75). Run again, with the same or another agent. |
| `blocked` | A step is blocked (driver exit 11). Read the gate logs. |
| `locked` | Another driver held the lock for this child plan (driver exit 3). |
| `stopped` | Any other exit, or a result that failed the checks. |

### status

Read only. The tool prints the recorded state of each target.

### verify

Read only. The tool uses Git plumbing only (`git rev-parse`, `git cat-file`, `git ls-tree`, `git merge-base`). It does not call the driver's `--status`, because that can create branches.

- For `run=yes`: the recorded plan SHA is equal to `refs/heads/plan/<child_plan>`. The plan descends from the seed commit. The plan has the same step files as the seed. Each step is `done`, has driver evidence and has the original gate text from the seed. The gate logs did not change.
- For `run=no`: the seed commit is on `rollout/<child_plan>`.

The tool prints a total line. It exits nonzero if one target fails.

A child whose base commit has a `test-levels.toml` needs more. `verify` requires a fresh acceptance record of the full level for the final commit of the child. It reads the record in the runtime directory of the child. `verify` also fails while a contract check is owed for that commit (see [Contract checks](#contract-checks)). A child whose base has no declaration verifies as before.

### published

The tool runs `git fetch origin` in each target. This is the only change: it updates remote-tracking refs. Then the tool checks that the final commit (the seed commit for `run=no`) is an ancestor of `origin/<base>`. It exits nonzero if one is not.

## Operator amendments

Sometimes the operator must change a child plan while it runs: a seed defect, a new library pin, or a gate that cannot pass. Commit the change on `plan/<child_plan>` (in the child `_plan` worktree, while the child driver is stopped). The commit may change only files under `plans/<child_plan>/`. Then record it:

```bash
python3 lib/fanout.py amend --plan-dir DIR --wave NAME --repo REPO --commit SHA --reason "one line: why"
```

- `verify` accepts a changed gate only when a recorded amendment commit made that change. It prints every amendment with its reason.
- A gate change in any other commit (for example by an agent) still fails `verify`, also when a later amendment exists. An amendment cannot make an earlier, unrecorded change legal.
- Amendments must form a line: each one descends from the seed or from the previous amendment, and all are on the plan branch.
- The command takes the wave lock. Run it when no `run` of that wave is active.
- Review each amendment like code. The reason is the audit trail in every `verify` report.
- An amendment does not reach a step worktree that exists already. The driver does not start such a step (`AMENDED STEP`). Record the amendment first. Then use the driver option `--reconcile` (see the [orchestrator guide](orchestration.md)). If the step was blocked, the amendment must also set `status: pending`, and you set `attempts/<step>` to `0`.
- `amend` does not let you add a step: `verify` requires the same step files as the seed. For new work, use a separately verified follow-up plan.

## Operator follow-ups

After a run is done, the operator sometimes adds a fix before publishing, for example a file that a review found missing. This commit is not a plan change, so `amend` refuses it. Commit it on `plan/<child_plan>` and record it:

```bash
python3 lib/fanout.py followup --plan-dir DIR --wave NAME --repo REPO --commit SHA --reason "one line: why"
```

- Each follow-up is exactly one commit. Its parent is the final commit of the run or the previous follow-up. Record each commit one at a time.
- A follow-up may not change `plans/<child_plan>/`. The gates, the steps and the evidence stay as the run left them.
- `verify` checks the child steps at the recorded final commit and accepts the last follow-up as the branch head. It prints every follow-up with its reason.

## Contract checks

A producer declares a `[[contract]]` rule in its `test-levels.toml` for paths that other repositories use (see [test levels](test-levels.md)). `lib/contracts.py` holds the owed and discharged checks. The operator runs it. It never pushes and never changes a checkout. It needs `REPOS_ROOT` and `RALPH_WORK`.

1. Before the merge, `python3 lib/checkpoint.py contract REPO PLAN WORK HEAD --base BASE` runs the `check` of each rule that the change matches. On a pass, it writes one owed record for each consumer. On a failure, it exits 13 and writes no record.
2. Acceptance fails while a record is owed for the plan head. The message names the contract, the consumer and the command to run.
3. `python3 lib/contracts.py run REPO PLAN WORK` discharges the records. For each consumer under `REPOS_ROOT`, it makes a scratch worktree of the default branch (`origin/HEAD`, `main` or `master`). Dirt in the checkout of the consumer is not seen. It sets `CONTRACT_PRODUCER` to a scratch worktree of the producer candidate. Then it runs the check that the consumer declares for the contract name.
4. `python3 lib/contracts.py status REPO PLAN WORK` lists the owed and the discharged records.

A consumer declares its check in its own `test-levels.toml`: a `[[contract]]` rule with the same `name`. Its `check` is the consumer check. A record stays owed if the consumer is not under `REPOS_ROOT`, has no rule with that name, or the check fails. A passing discharge covers each owed record whose commit is an ancestor of the candidate. A later change to the same paths is owed again.

Exit codes of `contracts.py`: 0 nothing is owed, 13 a record is still owed, 2 bad input.

## Normal procedure

1. Write the seeds and `waves/<wave>.tsv` in the parent plan. Commit them.
2. Run `ready`. Fix each failure.
3. Run `run`. Use `--child-env` only for variables that the children need.
4. Run `verify`.
5. Review and merge each `plan/<child_plan>` branch into its base through a pull request.
6. Run `published`.

## Recovery

| Situation | Action |
| --- | --- |
| The tool or the computer stopped. | Run the same `run` command again. Recorded worktrees are reused after an identity check. Done targets are not run again. |
| `limit` | Run `run` again later, or with another `--agent`. |
| `blocked` or `stopped` | Read `logs/<repo>.out` and the driver gate logs in `$RALPH_WORK/<repo>/<child_plan>/logs/`. Fix the cause in the child plan. Then run `run` again. |
| "driver lock is held" | A driver still runs for that target. Wait for it, or stop it. Then run `run` again. |
| "base branch advanced after provisioning" | The base changed before the child finished. Remove the worktree and the `rollout/<child_plan>` branch, delete `targets/<repo>.json`, then provision again. |
| "seed differs from the provisioned seed" | Restore the seed, or start again as above. |
| "no recorded provenance" | A branch, worktree or runtime directory exists that the tool did not create. Find out where it came from. Do not delete it before you know. |
| `verify` fails for a done target | The plan branch, a gate or a gate log changed after the run. Find out why before you merge. |
| "gate text differs from the seed and from every recorded operator amendment" | If the change is an operator change, record it with `amend` (see above). If not, find out who changed the gate before you merge. |

---
gist: "Read when: the user says PR it or runs /prit, or you must change how a branch is pushed, merged and cleaned up."
---
# prit: "PR it"

`/prit` takes the current branch from "work done" to "merged". It replaces one long chained command with five small scripts. An agent runs them one at a time and stops between them to ask you questions.

A skill does not bypass permission checks. The gain is that each step is one simple command. You can review it, allow it by name, and the agent pauses at each decision.

## How to use it

- Claude Code: type `/prit`.
- Codex: ask for the `prit` skill, or say "PR it".

The skill has two real copies: `.agents/skills/prit/SKILL.md` (Codex) and `.claude/skills/prit/SKILL.md` (Claude Code). There is no symbolic link, because links fail on some Windows checkouts. `.agents/skills/prit/SKILL.md` is the master. After you edit it, copy it to the other place. No test in this repository compares them (that test is in `repo-template`), so compare the two after each edit.

## Steps

The operator can run the [optional local review and repair cycle](orchestration.md#optional-fresh-review-and-gated-repair). For review after PR creation, run the open and merge steps separately. Review does not authorize a merge.

| Step | Script | What it does |
| --- | --- | --- |
| 1 | `scripts/prit-01-check.sh` | Shows branch, work tree, upstream and uncommitted files. Changes nothing. Exit 3 means the tree is dirty. |
| 2 | `scripts/prit-02-push.sh` | Pushes the branch if needed. Never forces. |
| 3 | `scripts/prit-03-open-pr.sh` | Opens a PR, or shows the open one. Rejects a body over 4000 characters. |
| 4 | `scripts/prit-04-merge.sh` | Squash-merges when checks pass. Never bypasses protection. |
| 5 | `scripts/prit-05-cleanup.sh` | Deletes the merged branch (remote and local) and lists finished branches. On the default branch it runs in prune mode (see below). |

## Why REST

The scripts use only the REST API (`gh api`), never `gh pr ...`. Those commands use the GraphQL API. GraphQL had an outage while REST kept working. One path is easier to test than a main path and a fallback.

## Merge evidence

Step 4 supports a same-repository PR to the current default branch. The current
base commit must be an ancestor of the PR head. The helper requires the latest
matching `context.yml` pull request run and its `controls`, `check`, and
`runner-tests` jobs to finish successfully for that head and run attempt.
Missing, stale, skipped, failed, or invalid evidence blocks the merge. If a
partial rerun does not provide all required jobs, rerun the full workflow.

The helper rechecks the PR and default branch before the merge request and
passes the head SHA to GitHub. The base can still change between that check and
the request. A strict latest-base branch rule is necessary to close that race.
The local repository must have the current base commit for the ancestry check.

## Rules that the agent follows

- At step 1, the agent summarizes each group of uncommitted files and recommends commit, discard or stash. You decide.
- At the end of a whole plan (not one step), the agent archives the plan to `plans/archive/<name>/` and commits it. The archive is then part of the PR.
- A PR body is short. The diff, the history and the archived plan carry the detail.
- Squash merge leaves the local branch "unmerged" for Git. Step 5 checks the PR on the host, then uses `git branch -D`.
- In a linked work tree, step 5 deletes the remote branch and asks before it removes the work tree.

## Prune mode (step 5 on the default branch)

Run `scripts/prit-05-cleanup.sh` while the default branch is checked out. It pulls the default branch and lists finished branches. Add `--also <branch>` for each branch that you confirm. A branch is finished only when both are true:

- No PR is open for it.
- Each copy (remote and local) is the head commit of a merged PR, or is already inside the default branch.

A copy with newer commits than its merged PR is kept. A branch that sits at the tip of the default branch has no proof of merge and is kept. A local branch that is checked out in another work tree is never deleted. Its remote copy can be. Work trees are never removed in this mode.

## Limits of PR text

| Host | Limit of the PR description | prit limit |
| --- | --- | --- |
| Azure DevOps | 4000 characters | 4000 |
| GitHub | 65536 characters | 4000 (the same, to stay portable) |

The target is 1500 characters.

## Not supported yet

- Azure DevOps. Steps 3 to 5 call the GitHub REST API with `gh api`. A host check in `scripts/prit-lib.sh` and calls to `az repos pr` are the work to do.
- Conflict resolution. The scripts stop and report.

## Install in another repository (repo-template only)

The two install scripts live only in repo-template. They are not copied to other repositories.

Run `scripts/prit-install-into.sh <path-of-repository>`. Add `--update` to replace an older copy of the skill files. It copies the skill (both copies) and the scripts, and it never overwrites a different file.

## Install for your user account

In `repo-template`, run `scripts/prit-install-user.sh`. It copies `SKILL.md` to the user skill folders of Claude Code (`~/.claude/skills/prit`) and Codex (`~/.codex/skills/prit`). In WSL it also does this for the Windows profile (`%USERPROFILE%`). Use `--dry-run` to see the targets. The user copy holds only `SKILL.md`. It needs the `scripts/prit-*.sh` files in the repository where you run it.

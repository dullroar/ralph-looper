#!/usr/bin/env bash
# Shared helpers for the prit-*.sh scripts.
#
# Run me when: never directly. The prit-*.sh scripts source it.
#
# Each helper prints one value or stops the caller with a clear error.

die() {
  echo "prit: $*" >&2
  exit 1
}

need_gh() {
  command -v gh >/dev/null 2>&1 || die "the gh command is not installed or not on PATH"
}

in_repo() {
  git rev-parse --is-inside-work-tree >/dev/null 2>&1 || die "not inside a Git work tree"
}

current_branch() {
  git symbolic-ref --quiet --short HEAD || die "detached HEAD: check out a branch first"
}

# Default branch: origin/HEAD first, then the host, then main or master.
default_branch() {
  local ref b
  if ref=$(git symbolic-ref --quiet --short refs/remotes/origin/HEAD 2>/dev/null); then
    echo "${ref#origin/}"
    return 0
  fi
  if command -v gh >/dev/null 2>&1; then
    ref=$(gh api 'repos/{owner}/{repo}' --jq .default_branch 2>/dev/null || true)
    if [ -n "$ref" ]; then
      echo "$ref"
      return 0
    fi
  fi
  for b in main master; do
    if git show-ref --verify --quiet "refs/remotes/origin/$b"; then
      echo "$b"
      return 0
    fi
  done
  die "cannot find the default branch"
}

# Stop when the current branch is the default branch (never work or merge from it).
require_work_branch() {
  local branch def
  branch=$(current_branch)
  def=$(default_branch)
  [ "$branch" != "$def" ] || die "you are on the default branch '$def'. Create a branch first."
}

# Path of the main work tree (the first entry in the list).
primary_worktree() {
  git worktree list --porcelain | sed -n '1s/^worktree //p'
}

# True when this work tree is a linked work tree (not the main one).
is_linked_worktree() {
  [ "$(git rev-parse --git-dir)" != "$(git rev-parse --git-common-dir)" ]
}

# All host calls use the REST API (gh api). The GraphQL API behind "gh pr ..." has had outages
# while REST kept working. The {owner} and {repo} placeholders come from the git remote.

# Number of the open PR for a branch, or nothing.
open_pr_number() {
  gh api "repos/{owner}/{repo}/pulls?head={owner}:$1&state=open" --jq '.[0].number // empty'
}

# Number of a merged PR for a branch, or nothing.
merged_pr_number() {
  gh api "repos/{owner}/{repo}/pulls?head={owner}:$1&state=closed&per_page=100" \
    --jq '[.[] | select(.merged_at != null)][0].number // empty'
}

# Print the URL of a PR.
pr_url() {
  gh api "repos/{owner}/{repo}/pulls/$1" --jq .html_url
}

# CI state of a commit: pass, pending, fail or none. Combines check runs and commit statuses.
ci_state() {
  local sha=$1 runs status
  runs=$(gh api "repos/{owner}/{repo}/commits/$sha/check-runs?per_page=100" --jq \
    'if .total_count == 0 then "none"
     elif any(.check_runs[]; .status != "completed") then "pending"
     elif any(.check_runs[]; (.conclusion | IN("success", "neutral", "skipped")) | not) then "fail"
     else "pass" end')
  status=$(gh api "repos/{owner}/{repo}/commits/$sha/status" --jq \
    'if .total_count == 0 then "none" else .state end')
  case "$runs/$status" in
    fail/* | */failure | */error) echo fail ;;
    pending/* | */pending) echo pending ;;
    none/none) echo none ;;
    pass/success | pass/none | none/success) echo pass ;;
    *) echo fail ;;
  esac
}

# Verify the trusted workflow and named jobs for the same-repository PR candidate.
# The host branch rules must enforce a current base at merge time.
verify_pr_evidence() {
  python3 - "$@" <<'PY'
import json
from datetime import datetime
import subprocess
import sys
from urllib.parse import quote

number, sha, branch, *required = sys.argv[1:]
root = 'repos/{owner}/{repo}'

def api(path, pages=False):
    args = ['gh', 'api', root + path]
    if pages:
        args += ['--paginate', '--slurp']
    result = subprocess.run(args, text=True, capture_output=True, check=True)
    return json.loads(result.stdout)

def insist(condition, message):
    if not condition:
        raise ValueError(message)

def snapshot():
    repo = api('')
    pr = api('/pulls/' + number)
    name, base = repo['full_name'], repo['default_branch']
    insist(isinstance(name, str) and bool(name) and isinstance(base, str) and bool(base), 'invalid repository')
    current = api('/branches/' + base)['commit']['sha']
    insist(isinstance(current, str) and len(current) == 40, 'invalid base SHA')
    insist(pr['number'] == int(number) and pr['state'] == 'open', 'PR is not open')
    insist(pr['head']['sha'] == sha and pr['head']['ref'] == branch, 'PR head differs')
    insist(pr['head']['repo']['full_name'] == name and pr['base']['repo']['full_name'] == name, 'PR is not same-repository')
    insist(pr['base']['ref'] == base and pr['base']['sha'] == current, 'PR base is not current default branch')
    created = datetime.fromisoformat(pr['created_at'].replace('Z', '+00:00'))
    insist(created.utcoffset() is not None, 'invalid PR creation time')
    return name, base, current, created

def latest_run(name, base, current, created):
    pages = api('/actions/workflows/context.yml/runs?event=pull_request&per_page=100&branch=' + quote(branch, safe=''), True)
    insist(isinstance(pages, list) and pages, 'missing workflow runs')
    runs = []
    for page in pages:
        insist(isinstance(page, dict) and isinstance(page.get('workflow_runs'), list), 'invalid workflow runs')
        for run in page['workflow_runs']:
            insist(isinstance(run, dict), 'invalid workflow run')
            if run.get('head_branch') != branch or (run.get('head_repository') or {}).get('full_name') != name:
                continue
            insist(run.get('event') == 'pull_request' and isinstance(run.get('path'), str) and run['path'].split('@')[0] == '.github/workflows/context.yml', 'invalid workflow producer')
            prs = run['pull_requests']
            insist(isinstance(prs, list), 'invalid PR associations')
            run_created = datetime.fromisoformat(run['created_at'].replace('Z', '+00:00'))
            insist(run_created.utcoffset() is not None, 'invalid run creation time')
            if run_created < created:
                continue
            if prs:
                matches = [p for p in prs if p['number'] == int(number)]
                if not matches:
                    continue
                insist(len(matches) == 1, 'duplicate PR association')
            insist(type(run['run_number']) is int and type(run['run_attempt']) is int and type(run['id']) is int, 'invalid run identity')
            runs.append(run)
    insist(runs, 'no matching workflow run')
    runs.sort(key=lambda r: (r['run_number'], r['run_attempt']), reverse=True)
    run = runs[0]
    insist(len(runs) == 1 or (run['run_number'], run['run_attempt']) != (runs[1]['run_number'], runs[1]['run_attempt']), 'ambiguous latest run')
    insist(run['head_sha'] == sha and run['status'] == 'completed' and run['conclusion'] == 'success', 'latest workflow run is not successful for this head')
    if run['pull_requests']:
        p = next(p for p in run['pull_requests'] if p['number'] == int(number))
        insist(p['head']['ref'] == branch and p['head']['sha'] == sha and p['base']['ref'] == base and p['base']['sha'] == current, 'PR association differs')
    return run

try:
    insist(required and len(set(required)) == len(required), 'invalid required job names')
    name, base, current, created = snapshot()
    subprocess.run(['git', 'merge-base', '--is-ancestor', current, sha], check=True, capture_output=True)
    run = latest_run(name, base, current, created)
    pages = api('/actions/runs/%s/attempts/%s/jobs?per_page=100' % (run['id'], run['run_attempt']), True)
    insist(isinstance(pages, list) and pages, 'missing jobs')
    jobs = []
    for page in pages:
        insist(isinstance(page, dict) and isinstance(page.get('jobs'), list), 'invalid jobs')
        jobs.extend(page['jobs'])
    for job_name in required:
        matches = [j for j in jobs if isinstance(j, dict) and j.get('name') == job_name]
        insist(len(matches) == 1, 'missing or duplicate required job: ' + job_name)
        job = matches[0]
        insist(job['run_id'] == run['id'] and job['head_sha'] == sha and job['status'] == 'completed' and job['conclusion'] == 'success', 'required job did not succeed: ' + job_name)
    insist(snapshot() == (name, base, current, created), 'PR or base changed during verification')
    latest = latest_run(name, base, current, created)
    insist((latest['id'], latest['run_number'], latest['run_attempt']) ==
           (run['id'], run['run_number'], run['run_attempt']), 'workflow run changed during verification')
    print('workflow: current successful run and required jobs')
except (ValueError, KeyError, TypeError, AttributeError, IndexError, subprocess.SubprocessError, OSError) as exc:
    print('prit: cannot verify PR evidence: ' + str(exc), file=sys.stderr)
    sys.exit(1)
PY
}

# Head commits of the merged PRs of a branch, one per line.
merged_pr_head_shas() {
  gh api "repos/{owner}/{repo}/pulls?head={owner}:$1&state=closed&per_page=100" \
    --jq '.[] | select(.merged_at != null) | .head.sha'
}

# Path of the work tree where a branch is checked out, or nothing.
branch_checkout_path() {
  git worktree list --porcelain | awk -v b="refs/heads/$1" '/^worktree /{p=substr($0,10)} $0=="branch " b {print p}'
}

# Succeeds when a branch is finished and safe to delete: it is not the default branch, no PR is open
# for it, and every copy of it (remote and local) is either the head commit of a merged PR or already
# inside the default branch. A copy with newer commits than its merged PR is not finished.
# A branch that sits exactly at the tip of the default branch has no proof of merge, so it is kept.
branch_is_done() {
  local b=$1 def=$2 shas ref tip found=0
  [ "$b" != "$def" ] || return 1
  [ -z "$(open_pr_number "$b")" ] || return 1
  shas=$(merged_pr_head_shas "$b")
  for ref in "refs/remotes/origin/$b" "refs/heads/$b"; do
    git show-ref --verify --quiet "$ref" || continue
    found=1
    tip=$(git rev-parse "$ref")
    if [ -n "$shas" ] && printf '%s\n' "$shas" | grep -qx "$tip"; then continue; fi
    [ "$tip" != "$(git rev-parse "origin/$def")" ] || return 1
    git merge-base --is-ancestor "$tip" "origin/$def" 2>/dev/null || return 1
  done
  [ "$found" -eq 1 ]
}

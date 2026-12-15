#!/usr/bin/env python3
"""Run me when: a step changed a path of a `[[contract]]` rule and the consumers must run their checks, or you want to
know which contract checks are owed (design: plans/archive/test-scheduling/design.md, "Cross-repository contracts").

Usage:
  contracts.py owed   REPO PLAN WORK COMMIT --base BASE   write one owed record for each consumer of each rule
                                                           that a change from BASE to COMMIT matches
  contracts.py run    REPO PLAN WORK [--candidate COMMIT] [--shell bash|pwsh] [--default-timeout MIN]
                                                           discharge the owed records for the candidate
  contracts.py status REPO PLAN WORK [--head COMMIT]       list the owed and the discharged records

A consumer declares its check for a contract in its own `test-levels.toml`: a `[[contract]]` rule with the same
`name`. Its `check` is the consumer check. Its `paths` are the paths that it depends on.

`run` needs REPOS_ROOT and RALPH_WORK. For each owed consumer it makes a scratch worktree of the default branch of
the consumer (the checkout of the consumer is never read, so dirt in it does not count) and a scratch worktree of the
producer candidate. It sets CONTRACT_PRODUCER to the candidate and runs the consumer check in the consumer worktree.
It never pushes and never changes a branch, an index or a working tree of a checkout.

A record stays owed when the consumer is not under REPOS_ROOT, has no check for the contract, or the check fails.
A discharge covers every owed record whose commit is an ancestor of the candidate. Acceptance fails while a record
is owed for the plan head (lib/checkpoint.py).

Exit codes: 0 = nothing owed after the command. 13 = a record is still owed. 2 = bad input or an error.
Needs Python 3.11 or later."""
from __future__ import annotations

import argparse
import contextlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import evidence  # noqa: E402
import levels  # noqa: E402
import usage  # noqa: E402

STILL_OWED = 13
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


class Error(Exception):
    pass


def git(repo, *args, allow_fail=False) -> str:
    run = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if run.returncode != 0:
        if allow_fail:
            return ""
        raise Error(f"git {args[0]} failed: {run.stderr.strip()}")
    return run.stdout.strip()


def is_ancestor(repo, old, new) -> bool:
    return subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", old, new],
                          capture_output=True).returncode == 0


def rules_at(repo, commit) -> list[dict]:
    """The `[[contract]]` rules of the declaration at COMMIT. No declaration: an empty list."""
    raw = usage.declaration_at(str(repo), commit)
    if raw is None:
        return []
    with tempfile.TemporaryDirectory(prefix="contracts-decl-") as tmp:
        try:
            return usage.load_declaration(levels, raw, tmp)[1].get("contract", [])
        except ValueError as exc:
            raise Error(f"test-levels.toml at {commit[:12]} is invalid: {str(exc).splitlines()[0]}") from exc


def matched_rules(repo, base, commit) -> list[dict]:
    """The contract rules whose paths a change from BASE to COMMIT touches. The rules are read at COMMIT."""
    paths = git(repo, "diff", "--name-only", "--no-renames", base, commit).splitlines()
    return [r for r in rules_at(repo, commit) if any(levels.matches(p, r["paths"]) for p in paths)]


def record(plan, kind, commit, tree, contract, consumer, command, result) -> dict:
    return {"kind": kind, "role": "head", "level": "full", "plan": plan, "step": None, "tree": tree,
            "commit": commit, "exact": True, "contract": contract, "consumer": consumer,
            "command_digest": evidence.sha256_text(command), "result": result}


def write_owed(repo, plan, work, commit, rules) -> list[str]:
    """Write one owed record for each consumer of each rule, unless the same one is already owed. Return the keys."""
    tree = git(repo, "rev-parse", f"{commit}^{{tree}}")
    records, _ = evidence.read_records(work)
    known = {(r.get("contract"), r.get("consumer"), r.get("commit")) for r in records if r.get("kind") == "owed"}
    keys = []
    for rule in rules:
        for consumer in rule["consumers"]:
            keys.append(f"{rule['name']}@{consumer}")
            if (rule["name"], consumer, commit) not in known:
                evidence.write_record(work, record(plan, "owed", commit, tree, rule["name"], consumer,
                                                   rule["check"], "pass"))
    return keys


def outstanding(repo, work, head) -> list[dict]:
    """The owed records for commits of HEAD that no passing discharge covers.

    A discharge covers an owed record when the owed commit is an ancestor of the candidate that it checked, and the
    candidate is an ancestor of HEAD (or HEAD)."""
    records, _ = evidence.read_records(work)
    owed, done = [], []
    for r in records:
        if not r.get("contract") or not isinstance(r.get("commit"), str):
            continue
        if r.get("kind") == "owed" and is_ancestor(repo, r["commit"], head):
            owed.append(r)
        elif r.get("kind") == "discharged" and r.get("result") == "pass" and is_ancestor(repo, r["commit"], head):
            done.append(r)
    out, seen = [], set()
    for o in owed:
        key = (o["contract"], o.get("consumer"), o["commit"])
        covered = any(d["contract"] == o["contract"] and d.get("consumer") == o.get("consumer")
                      and is_ancestor(repo, o["commit"], d["commit"]) for d in done)
        if not covered and key not in seen:
            seen.add(key)
            out.append(o)
    return out


def describe(o, repo, plan, work) -> str:
    return (f"contract {o['contract']} is owed by consumer {o.get('consumer')} for commit {o['commit'][:12]}. "
            f"Operator: run `python3 lib/contracts.py run {repo} {plan} {work}` with REPOS_ROOT and RALPH_WORK set")


def default_branch_commit(consumer) -> tuple[str, str]:
    """Return (branch name, commit) of the default branch of a consumer checkout."""
    head = git(consumer, "symbolic-ref", "--short", "refs/remotes/origin/HEAD", allow_fail=True)
    for name in ([head] if head else []) + ["main", "master"]:
        commit = git(consumer, "rev-parse", "--verify", "--quiet", f"refs/heads/{name}^{{commit}}", allow_fail=True)
        if not commit and name == head:
            commit = git(consumer, "rev-parse", "--verify", "--quiet", f"refs/remotes/{name}^{{commit}}",
                         allow_fail=True)
        if commit:
            return name, commit
    raise Error("no default branch (origin/HEAD, main or master)")


@contextlib.contextmanager
def scratch(repo, folder: Path, commit: str):
    """A detached scratch worktree of COMMIT in FOLDER. It is removed when the block ends."""
    if folder.exists():   # a killed run can leave the folder
        subprocess.run(["git", "-C", str(repo), "worktree", "remove", "--force", str(folder)], capture_output=True)
        shutil.rmtree(folder, ignore_errors=True)
    folder.parent.mkdir(parents=True, exist_ok=True)
    made = subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", "--detach", str(folder), commit],
                          capture_output=True, text=True)
    if made.returncode != 0:
        raise Error(f"cannot make a scratch worktree: {made.stderr.strip()}")
    try:
        yield folder
    finally:
        subprocess.run(["git", "-C", str(repo), "worktree", "remove", "--force", str(folder)], capture_output=True)
        shutil.rmtree(folder, ignore_errors=True)
        subprocess.run(["git", "-C", str(repo), "worktree", "prune"], capture_output=True)


def consumer_check(consumer_repo, commit, contract) -> str | None:
    for rule in rules_at(consumer_repo, commit):
        if rule["name"] == contract:
            return rule["check"]
    return None


def discharge_one(ctx, o, producer) -> str:
    """Run the consumer check for one owed record. Return a line for the operator."""
    name, consumer = o["contract"], o.get("consumer", "")
    where = f"contract {name}, consumer {consumer}"
    if not isinstance(consumer, str) or not NAME.fullmatch(consumer):
        return f"OWED: {where}: the consumer name is not valid"
    path = ctx["repos"] / consumer
    if not (path / ".git").exists():
        return (f"OWED: {where}: the consumer is not under REPOS_ROOT. Operator: put a clone of {consumer} there "
                f"and run `python3 lib/contracts.py run` again")
    try:
        branch, commit = default_branch_commit(path)
        command = consumer_check(path, commit, name)
    except Error as exc:
        return f"OWED: {where}: {exc}"
    candidate, tree = ctx["candidate"], ctx["tree"]
    if command is None:
        evidence.write_record(ctx["work"], record(ctx["plan"], "discharged", candidate, tree, name, consumer,
                                                  "none", "error"))
        return f"OWED: {where}: {consumer} has no check for this contract on {branch}. The consumer must declare one"
    logs = Path(ctx["work"]) / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    log = logs / f"contract-{name}-{consumer}-{candidate[:12]}.out"
    folder = ctx["scratch"] / "consumer" / consumer
    with scratch(path, folder, commit):
        before = os.environ.get("CONTRACT_PRODUCER")
        os.environ["CONTRACT_PRODUCER"] = str(producer)
        try:
            _, result = usage.run_commands(str(folder), log, [command], ctx["shell"], ctx["minutes"])
        finally:
            if before is None:
                os.environ.pop("CONTRACT_PRODUCER", None)
            else:
                os.environ["CONTRACT_PRODUCER"] = before
    evidence.write_record(ctx["work"], record(ctx["plan"], "discharged", candidate, tree, name, consumer,
                                              command, result))
    if result == "pass":
        return f"DISCHARGED: {where}: passed on {branch} {commit[:12]}"
    return f"OWED: {where}: the consumer check result is {result} on {branch} {commit[:12]}; log: logs/{log.name}"


def run(repo, plan, work, candidate, shell, minutes) -> int:
    repos, ralph = os.environ.get("REPOS_ROOT", ""), os.environ.get("RALPH_WORK", "")
    if not repos or not ralph:
        raise Error("REPOS_ROOT and RALPH_WORK must be set")
    if not Path(repos).is_absolute() or not Path(ralph).is_absolute():
        raise Error("REPOS_ROOT and RALPH_WORK must be absolute paths")
    candidate = git(repo, "rev-parse", "--verify", f"{candidate}^{{commit}}")
    todo = outstanding(repo, work, candidate)
    if not todo:
        print("contracts: nothing is owed for this candidate")
        return 0
    base = Path(ralph) / "contracts" / Path(work).parent.name / plan
    ctx = {"repos": Path(repos), "work": work, "plan": plan, "shell": shell, "minutes": minutes,
           "candidate": candidate, "tree": git(repo, "rev-parse", f"{candidate}^{{tree}}"), "scratch": base}
    left = 0
    with scratch(repo, base / "producer", candidate) as producer:
        for o in todo:
            line = discharge_one(ctx, o, producer)
            print(line)
            left += not line.startswith("DISCHARGED")
    print(f"contracts: {len(todo) - left} discharged, {left} still owed")
    return STILL_OWED if left else 0


def status(repo, plan, work, head) -> int:
    head = git(repo, "rev-parse", "--verify", f"{head}^{{commit}}")
    records, _ = evidence.read_records(work)
    waiting = outstanding(repo, work, head)
    for o in waiting:
        print("owed: " + describe(o, repo, plan, work))
    for r in records:
        if r.get("kind") == "discharged" and r.get("contract"):
            print(f"discharged: contract {r['contract']}, consumer {r.get('consumer')}, candidate "
                  f"{str(r.get('commit'))[:12]}: {r.get('result')}")
    if not waiting:
        print("contracts: nothing is owed")
    return STILL_OWED if waiting else 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("mode", choices=("owed", "run", "status"))
    ap.add_argument("repo")
    ap.add_argument("plan")
    ap.add_argument("work")
    ap.add_argument("commit", nargs="?", default="HEAD")
    ap.add_argument("--base", default="")
    ap.add_argument("--candidate", default="HEAD")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--shell", choices=("bash", "pwsh"), default="bash")
    ap.add_argument("--default-timeout", type=float, default=15)
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        print(__doc__, file=sys.stderr)
        return 2
    os.environ.pop("GIT_DIR", None)
    try:
        if a.mode == "owed":
            if not a.base:
                raise Error("owed needs --base")
            commit = git(a.repo, "rev-parse", "--verify", f"{a.commit}^{{commit}}")
            keys = write_owed(a.repo, a.plan, a.work, commit, matched_rules(a.repo, a.base, commit))
            print("contracts: owed: " + (", ".join(keys) if keys else "none"))
            return 0
        if a.mode == "run":
            return run(a.repo, a.plan, a.work, a.candidate, a.shell, a.default_timeout)
        return status(a.repo, a.plan, a.work, a.head)
    except (Error, evidence.Bad, OSError) as exc:
        print(f"contracts: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

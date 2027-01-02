#!/usr/bin/env python3
"""Run me when: you must decide or run a regression checkpoint, the acceptance run or a manual check on the plan head.

Regression checkpoints, acceptance and `--check` for both drivers (design: plans/archive/test-scheduling/design.md,
"The schedule"). The driver holds its lock and no worker runs when it calls this tool.

Usage:
  checkpoint.py after-batch REPO PLAN WORK HEAD [--every N] [--shell bash|pwsh] [--default-timeout MIN]
  checkpoint.py acceptance  REPO PLAN WORK HEAD [--shell bash|pwsh] [--default-timeout MIN]
  checkpoint.py check       REPO PLAN WORK HEAD --level regression|full [--shell bash|pwsh] [--default-timeout MIN]

  after-batch  A regression checkpoint is due when N steps merged since the last fresh record (N = regression_every,
               0 = never by count), or when a merged step ran its owed level beside batch peers (the combined plan
               head was never tested). The level runs in a detached worktree of HEAD in WORK/checkpoint/tree.
               A failure runs the level on each merge since the last fresh record, oldest first, and names the
               first failing merge.
  acceptance   All steps are done. A fresh record of kind `acceptance` and level `full` for the tree of HEAD
               ends the run at once. Else the full level runs with its test IDs.
  check        Run a level on HEAD now. The record has kind `manual`. It prints the duration of each command,
               so a planner can see the time "alone" and "under load" (the load average is printed too).
  contract     checkpoint.py contract REPO PLAN WORK HEAD --base BASE [--shell S] [--default-timeout MIN]
               The owed check before the merge. If the change from BASE to HEAD matches a `[[contract]]` rule, run its
               `check` in a detached worktree of HEAD. On a pass, write one owed record for each consumer
               (lib/contracts.py discharges them). On a failure: exit 13, no record. No match: nothing happens.
               Acceptance fails while a record is owed for the plan head (ACCEPTANCE BLOCKED).
  escalate     checkpoint.py escalate [--batch-dir DIR --self STEP] -- USAGE-ARGS...
               The owed-level check of a step (lib/usage.py --escalate, with the same arguments). If the owed level has
               `exclusive = true`, it first waits until the batch peers have finished their work (DIR/<step>.done) or
               wait for the same lock (DIR/<step>.xwait), then takes exclusive.lock. The record names the wait.

An exclusive level runs under exclusive.lock in the runtime root (the parent of the parent of WORK): one holder for
the host, also for two drivers and the children of one fan-out. A killed holder frees the lock (see levels.HostLock).

Without test-levels.toml at HEAD the tool does nothing (exit 0, except for `check`: exit 2).
A checkpoint never changes a step, an attempt count or the plan branch.
Exit codes: 0 = nothing due, or the check passed. 13 = a check failed. 2 = bad input or an error.
Needs Python 3.11 or later."""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import contracts  # noqa: E402
import evidence  # noqa: E402
import levels  # noqa: E402
import usage  # noqa: E402

FAILED = 13
KINDS = ("checkpoint", "acceptance", "manual")
STRONGER = {"regression": ("regression", "full"), "full": ("full",)}


class Error(Exception):
    pass


def git(repo, *args) -> str:
    run = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if run.returncode != 0:
        raise Error(f"git {args[0]} failed: {run.stderr.strip()}")
    return run.stdout.strip()


def is_ancestor(repo, old, new) -> bool:
    return subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", old, new],
                          capture_output=True).returncode == 0


def due(count: int, every: int, beside_peers: bool) -> str:
    """Return the reason that a regression checkpoint is due, or an empty string."""
    if every > 0 and count >= every:
        return f"{count} merged step(s) since the last fresh record (regression_every {every})"
    if beside_peers:
        return "a merged step ran its owed level beside batch peers"
    return ""


def merges_since(repo, plan: str, base: str | None, head: str) -> list[tuple[str, str]]:
    """The merge commits of the steps of PLAN on the first-parent line after BASE, oldest first: (commit, step)."""
    span = f"{base}..{head}" if base else head
    prefix = f"plan({plan}): merge "
    out = git(repo, "log", "--first-parent", "--merges", "--reverse", "--format=%H%x09%s", span)
    found = []
    for line in out.splitlines():
        sha, _, subject = line.partition("\t")
        if subject.startswith(prefix):
            found.append((sha, subject[len(prefix):].strip()))
    return found


class Target:
    """The declaration of the plan head, and the digests that a record must name."""

    def __init__(self, repo, head, folder):
        self.raw = usage.declaration_at(str(repo), head)
        self.data = self.path = None
        if self.raw is not None:
            try:
                self.path, self.data = usage.load_declaration(levels, self.raw, folder)
            except ValueError as exc:
                raise Error(f"test-levels.toml at {head[:12]} is invalid: {str(exc).splitlines()[0]}") from exc

    def checkpoint_level(self) -> str:
        return "regression" if "regression" in self.data["levels"] else "full"

    def digests(self, level: str) -> tuple[str, str]:
        return levels.commands_digest(self.data["levels"][level]), hashlib.sha256(self.raw).hexdigest()


def last_fresh(repo, records, target: Target, level: str, head: str):
    """The latest passing, exact record of this level or a stronger one on a commit before HEAD, or None."""
    best = None
    for rec in records:
        if rec.get("kind") not in KINDS or rec.get("role") == "bisect" or rec.get("result") != "pass":
            continue
        lv = rec.get("level")
        if lv not in STRONGER[level] or lv not in target.data["levels"] or rec.get("exact") is not True:
            continue
        command, declaration = target.digests(lv)
        commit = rec.get("commit")
        if (rec.get("command_digest") != command or rec.get("declaration_digest") != declaration
                or not isinstance(commit, str) or not is_ancestor(repo, commit, head)):
            continue
        best = rec
    return best


def beside_peers(records, steps: list[str]) -> bool:
    wanted = set(steps)
    for rec in records:
        if (rec.get("kind") == "escalation" and rec.get("role") == "step" and rec.get("step") in wanted
                and rec.get("result") == "pass" and (rec.get("conditions") or {}).get("peers")):
            return True
    return False


def load_average():
    try:
        return round(os.getloadavg()[0], 2)
    except (AttributeError, OSError):
        return None


def drop_tree(repo, folder: Path) -> None:
    if folder.exists():
        subprocess.run(["git", "-C", str(repo), "worktree", "remove", "--force", str(folder)], capture_output=True)
        shutil.rmtree(folder, ignore_errors=True)
    subprocess.run(["git", "-C", str(repo), "worktree", "prune"], capture_output=True)


def run_level(ctx, commit: str, level: str, kind: str, role: str, want_ids: bool) -> dict:
    """Run LEVEL on COMMIT in a detached worktree, write one evidence record, remove the worktree.

    Return {result, log, tree, commit, reason}."""
    repo, work = ctx["repo"], Path(ctx["work"])
    target = ctx["target"]
    lv = target.data["levels"][level]
    minutes = float(lv.get("timeout_minutes") or ctx["default_timeout"])
    folder = work / "checkpoint" / "tree"
    folder.parent.mkdir(parents=True, exist_ok=True)
    drop_tree(repo, folder)   # a killed run can leave the folder
    made = subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", "--detach", str(folder), commit],
                          capture_output=True, text=True)
    if made.returncode != 0:
        raise Error(f"cannot make the checkpoint worktree: {made.stderr.strip()}")
    logs = work / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    log = logs / f"checkpoint-{level}-{commit[:12]}.out"
    tree = git(repo, "rev-parse", f"{commit}^{{tree}}")
    exclusive = bool(lv.get("exclusive"))
    lock = levels.HostLock(levels.runtime_root(work)) if exclusive else contextlib.nullcontext()
    try:
        with lock:
            # The load is read when the commands start: the host has no other exclusive check then.
            load = load_average()
            ends = []
            commands, result = usage.run_commands(str(folder), log, lv["commands"], ctx["shell"], minutes,
                                                  ends=ends)
        tree_after = evidence.tree_of(folder)
        ids, why, reason = None, "", ""
        if result == "pass" and want_ids and lv.get("ids"):
            ids, why = usage.collect_ids(str(folder), lv["ids"], log, work / "ids" / f"{tree}-{level}.tsv",
                                         ends=ends)
            if ids is None and kind == "acceptance":
                result, reason = "fail", f"the test IDs are unreadable: {why}"
        if reason:
            with open(log, "a", encoding="utf-8") as f:
                f.write(f"{reason}\n")
    finally:
        drop_tree(repo, folder)
    conditions = {"peers": [], "load1": load, "exclusive": exclusive,
                  "platform": f"{platform.system().lower()}-{platform.machine().lower()}"}
    if exclusive:
        conditions["lock_wait_ms"] = lock.wait_ms
    command, declaration = target.digests(level)
    rec = {"kind": kind, "role": role, "level": level, "plan": ctx["plan"], "step": None, "tree": tree,
           "exact": tree == tree_after, "commit": commit, "spec_commit": ctx["head"], "command_digest": command,
           "declaration_digest": declaration, "result": result, "commands": commands, "ids": ids,
           "conditions": conditions}
    evidence.write_record(work, rec)
    return {"result": result, "log": f"logs/{log.name}", "tree": tree, "commit": commit, "reason": reason,
            "commands": commands, "load1": load, "lock_wait_ms": getattr(lock, "wait_ms", None)}


def after_batch(ctx, every: int) -> int:
    repo, plan, work, head, target = ctx["repo"], ctx["plan"], ctx["work"], ctx["head"], ctx["target"]
    level = target.checkpoint_level()
    records, _ = evidence.read_records(work)
    latest = next((r for r in reversed(records) if r.get("kind") == "checkpoint" and r.get("role") == "head"
                   and r.get("level") == level), None)
    if (latest and latest.get("result") != "pass" and latest.get("commit") != head
            and is_ancestor(repo, latest["commit"], head) and not merges_since(repo, plan, latest["commit"], head)):
        # The orchestrator committed a plan change (a repair step) after the failure and no step merged since.
        # The repair must be able to run. The checkpoint runs again after the next merge.
        print(f"checkpoint: the plan head changed after the failed checkpoint at {latest['commit'][:12]}; "
              "steps can run (the checkpoint runs again after the next merge)")
        return 0
    base = last_fresh(repo, records, target, level, head)
    merges = merges_since(repo, plan, base["commit"] if base else None, head)
    if not merges:
        return 0
    reason = due(len(merges), every, beside_peers(records, [s for _, s in merges]))
    if not reason:
        return 0
    print(f"checkpoint: {level} level due at {head[:12]}: {reason}")
    done = run_level(ctx, head, level, "checkpoint", "head", True)
    if done["result"] == "pass":
        print(f"CHECKPOINT PASSED: {level} at {head[:12]} tree {done['tree'][:12]}")
        return 0
    first = None
    for sha, step in merges:
        if sha == head:
            first = (step, sha)   # the head is this merge: it failed above
            break
        if run_level(ctx, sha, level, "checkpoint", "bisect", False)["result"] != "pass":
            first = (step, sha)
            break
    found = f"{first[0]} {first[1][:12]}" if first else "none found (the failure is not in a step merge)"
    print(f"CHECKPOINT FAILED: {level} at {head[:12]}; first failing merge: {found}; log: {done['log']}")
    return FAILED


def fresh_acceptance(repo, work, head: str, target: Target):
    """The fresh acceptance record of the full level for the tree of HEAD, or None."""
    tree = git(repo, "rev-parse", f"{head}^{{tree}}")
    command, declaration = target.digests("full")
    want = {"tree": tree, "level": "full", "command_digest": command, "declaration_digest": declaration}
    records, _ = evidence.read_records(work)
    for i, rec in enumerate(records):
        if rec.get("kind") == "acceptance" and rec.get("level") == "full" \
                and evidence.first_reason(rec, i, records, want) is None:
            return rec
    return None


def contract_check(ctx, base: str) -> int:
    """The owed check before the merge: run the `check` of each contract rule that the change from BASE to HEAD
    matches, in a detached worktree of HEAD. If all pass, write one owed record for each consumer."""
    repo, plan, work, head = ctx["repo"], ctx["plan"], ctx["work"], ctx["head"]
    try:
        rules = contracts.matched_rules(repo, base, head)
    except contracts.Error as exc:
        raise Error(str(exc)) from exc
    if not rules:
        return 0
    folder = Path(work) / "checkpoint" / "contract-tree"
    drop_tree(repo, folder)
    made = subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", "--detach", str(folder), head],
                          capture_output=True, text=True)
    if made.returncode != 0:
        raise Error(f"cannot make the contract worktree: {made.stderr.strip()}")
    logs = Path(work) / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    try:
        for rule in rules:
            log = logs / f"contract-check-{rule['name']}-{head[:12]}.out"
            _, result = usage.run_commands(str(folder), log, [rule["check"]], ctx["shell"], ctx["default_timeout"])
            if result != "pass":
                print(f"CONTRACT CHECK FAILED: {rule['name']} at {head[:12]} (result {result}); log: logs/{log.name}")
                return FAILED
    finally:
        drop_tree(repo, folder)
    keys = contracts.write_owed(repo, plan, work, head, rules)
    print(f"CONTRACT CHECK PASSED: {', '.join(r['name'] for r in rules)} at {head[:12]}; owed: {', '.join(keys)}")
    return 0


def acceptance(ctx) -> int:
    repo, work, head, target = ctx["repo"], ctx["work"], ctx["head"], ctx["target"]
    tree = git(repo, "rev-parse", f"{head}^{{tree}}")
    owed = contracts.outstanding(repo, work, head)
    if owed:
        for o in owed:
            print(f"ACCEPTANCE BLOCKED: {contracts.describe(o, repo, ctx['plan'], work)}")
        return FAILED
    if fresh_acceptance(repo, work, head, target):
        print("acceptance: a fresh record of the full level exists for this tree; the level does not run again")
        print(f"ACCEPTED: full at {head[:12]} tree {tree[:12]}")
        return 0
    done = run_level(ctx, head, "full", "acceptance", "head", True)
    if done["result"] == "pass":
        print(f"ACCEPTED: full at {head[:12]} tree {done['tree'][:12]}")
        return 0
    why = f" ({done['reason']})" if done["reason"] else ""
    print(f"ACCEPTANCE FAILED: full at {head[:12]}{why}; log: {done['log']}")
    return FAILED


def manual(ctx, level: str) -> int:
    head, target = ctx["head"], ctx["target"]
    if level not in levels.DECLARED:
        raise Error("--level must be regression or full")
    if level not in target.data["levels"]:
        print(f"check: level {level} is not declared; the full level runs")
        level = "full"
    done = run_level(ctx, head, level, "manual", "head", True)
    commands = target.data["levels"][level]["commands"]
    for i, c in enumerate(done["commands"]):
        shown = commands[i] if i < len(commands) else "?"
        note = " (timeout)" if c.get("timeout") else ("" if c.get("exit") == 0 else f" (exit {c.get('exit')})")
        print(f"check: command {i + 1}: {c['ms'] / 1000:.1f} s{note}: {shown}")
    total = sum(c["ms"] for c in done["commands"]) / 1000
    waited = done["lock_wait_ms"]
    print(f"check: total {total:.1f} s; load average {done['load1']}"
          + (f"; waited {waited / 1000:.1f} s for the exclusive lock" if waited is not None else ""))
    if done["result"] == "pass":
        print(f"CHECK PASSED: {level} at {head[:12]} tree {done['tree'][:12]}")
        return 0
    print(f"CHECK FAILED: {level} at {head[:12]}; log: {done['log']}")
    return FAILED


def wait_for_peers(batch_dir: Path, me: str, peers: list[str], poll: float = 0.2) -> int:
    """Wait until each peer has finished (STEP.done) or waits for the lock (STEP.xwait). Return the wait in ms."""
    batch_dir.mkdir(parents=True, exist_ok=True)
    (batch_dir / f"{me}.xwait").write_text("", encoding="utf-8")
    start = time.monotonic()
    while True:
        busy = [p for p in peers if not (batch_dir / f"{p}.done").exists() and not (batch_dir / f"{p}.xwait").exists()]
        if not busy:
            return int((time.monotonic() - start) * 1000)
        time.sleep(poll)


def owed_exclusive(a) -> bool:
    """True if the level that the step owes has exclusive = true. Any problem: False (usage.py reports it)."""
    raw = usage.declaration_at(a.repo, a.commit)
    if raw is None or a.test_level not in ("", "regression", "full"):
        return False
    with tempfile.TemporaryDirectory(prefix="checkpoint-decl-") as tmp:
        try:
            decl, data = usage.load_declaration(levels, raw, tmp)
            base_tree = git(a.repo, "rev-parse", f"{a.commit}^{{tree}}")
            changed = [p for p in usage.tree_paths(a.cwd, base_tree, evidence.tree_of(a.cwd)) if p != a.step_file]
        except (ValueError, Error, evidence.Bad, subprocess.SubprocessError, OSError):
            return False
        level = levels.owed(data, decl, changed, a.test_level or None)["level"]
        if level == "focused":
            return False
        return bool(data["levels"].get(level, data["levels"]["full"]).get("exclusive"))


def escalate(argv: list[str]) -> int:
    """The owed-level check of a step, under exclusive.lock if the owed level is exclusive."""
    if "--" not in argv:
        print(__doc__, file=sys.stderr)
        return 2
    cut = argv.index("--")
    own, uargs = argv[:cut], argv[cut + 1:]
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--batch-dir", default="")
    ap.add_argument("--self", dest="me", default="")
    mine = ap.parse_args(own)
    peek = argparse.ArgumentParser(add_help=False)
    for name in ("--repo", "--commit", "--cwd", "--step-file", "--test-level", "--work", "--peers"):
        peek.add_argument(name, default="")
    a, _ = peek.parse_known_args(uargs)
    os.environ.pop("GIT_DIR", None)
    sys.argv = ["usage.py", "--escalate", *uargs]
    if not owed_exclusive(a):
        return usage.main()
    peers = [p for p in a.peers.split(",") if p and p != mine.me]
    peer_ms = wait_for_peers(Path(mine.batch_dir), mine.me, peers) if mine.batch_dir and mine.me else 0
    original = evidence.write_record
    with levels.HostLock(levels.runtime_root(a.work)) as lock:
        def write_record(work, rec):
            if rec.get("kind") == "escalation":
                rec = dict(rec, conditions=dict(rec["conditions"], exclusive=True, lock_wait_ms=lock.wait_ms,
                                                peer_wait_ms=peer_ms))
            return original(work, rec)
        evidence.write_record = write_record   # usage.py writes its records through this module
        try:
            return usage.main()
        finally:
            evidence.write_record = original


def main(argv: list[str]) -> int:
    if argv[:1] == ["escalate"]:
        return escalate(argv[1:])
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("mode", choices=("after-batch", "acceptance", "check", "contract"))
    ap.add_argument("repo")
    ap.add_argument("plan")
    ap.add_argument("work")
    ap.add_argument("head")
    ap.add_argument("--base", default="")
    ap.add_argument("--every", type=int, default=0)
    ap.add_argument("--level", default="")
    ap.add_argument("--shell", choices=("bash", "pwsh"), default="bash")
    ap.add_argument("--default-timeout", type=float, default=15)
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        print(__doc__, file=sys.stderr)
        return 2
    if a.every < 0:
        print("checkpoint: regression_every must be 0 or more", file=sys.stderr)
        return 2
    os.environ.pop("GIT_DIR", None)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        with tempfile.TemporaryDirectory(prefix="checkpoint-decl-") as tmp:
            head = git(a.repo, "rev-parse", a.head)
            target = Target(a.repo, head, tmp)
            if target.data is None:
                if a.mode == "check":
                    raise Error(f"no test-levels.toml at {head[:12]}")
                return 0
            ctx = {"repo": a.repo, "plan": a.plan, "work": a.work, "head": head, "target": target,
                   "shell": a.shell, "default_timeout": a.default_timeout}
            if a.mode == "contract":
                if not a.base:
                    raise Error("contract needs --base")
                return contract_check(ctx, git(a.repo, "rev-parse", a.base))
            if a.mode == "after-batch":
                return after_batch(ctx, a.every)
            if a.mode == "acceptance":
                return acceptance(ctx)
            return manual(ctx, a.level)
    except (Error, evidence.Bad, OSError) as exc:
        print(f"checkpoint: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""Run the plan checker of the target repository before the drivers start a worker. Both drivers use it.

Usage: target_preflight.py REPO PLAN WORK HEAD SESSION TIMEOUT_MINUTES
    REPO is the target repository, PLAN the plan name and WORK the work directory of the plan.
    HEAD is the commit of the plan branch that the driver selects from.
    SESSION names one driver process. A new process always checks again.
The driver holds the driver lock. Do not call this tool without the lock.

The checker is `scripts/plan_preflight.py` as committed in HEAD. The tool makes a detached worktree of HEAD
in WORK/preflight/tree and runs `python3 scripts/plan_preflight.py plans/PLAN` there. It never runs a copy
from a step worktree or an uncommitted edit. The checker rules stay in the target repository.
After exit 0 the driver selects steps from WORK/preflight/tree, so the selection is bound to the checked
revision. A passing result is used again in the same SESSION while `scripts/` and `plans/PLAN` in HEAD are
equal to the checked ones.

Exit 0 = dispatch is permitted (the checker passed, notes included, or HEAD has no checker).
Exit 1 = the checker found a conflict (or it failed with exit 1). Exit 2 = checker error.
If HEAD has no checker, WORK/preflight/tree does not exist and the tool prints a notice.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

CHECKER = "scripts/plan_preflight.py"


class Broken(Exception):
    pass


def git(repo: str, *args: str) -> str:
    run = subprocess.run(["git", "-C", repo, *args], capture_output=True, encoding="utf-8", errors="replace")
    if run.returncode != 0:
        raise Broken(f"git {args[0]} failed: {run.stderr.strip()}")
    return run.stdout


def entry(repo: str, head: str, path: str) -> tuple[str, str] | None:
    """Return (mode, object id) of PATH in HEAD, or None if HEAD does not have it."""
    out = git(repo, "ls-tree", head, "--", path)
    if not out:
        return None
    mode, _, oid = out.split("\t", 1)[0].split()
    return mode, oid


def inputs(repo: str, plan: str, head: str) -> list[str] | None:
    """Identify the checked inputs. None = HEAD really has no checker. A damaged checker raises."""
    scripts = entry(repo, head, "scripts")
    if scripts is None:
        return None
    if scripts[0] != "040000":
        raise Broken("`scripts` is not a directory in the plan commit")
    checker = entry(repo, head, CHECKER)
    if checker is None:
        return None
    if checker[0] not in ("100644", "100755"):
        raise Broken(f"{CHECKER} is not a regular file in the plan commit")
    git(repo, "cat-file", "blob", checker[1])  # the content must be readable
    plan_tree = entry(repo, head, f"plans/{plan}")
    return [scripts[1], plan_tree[1] if plan_tree else ""]


def remove_tree(repo: str, tree: Path) -> None:
    if tree.exists():
        subprocess.run(["git", "-C", repo, "worktree", "remove", "--force", str(tree)], capture_output=True)
        shutil.rmtree(tree, ignore_errors=True)
    git(repo, "worktree", "prune")
    if tree.exists():
        raise Broken(f"cannot remove {tree}")


def preflight(repo: str, plan: str, work: Path, head: str, session: str, minutes: float) -> int:
    folder = work / "preflight"
    tree, record = folder / "tree", folder / "pass.json"
    key = inputs(repo, plan, head)
    state = {"session": session, "inputs": key}
    try:
        passed = json.loads(record.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        passed = None
    if passed == state and (key is None or (tree / CHECKER).is_file()):
        if key is None:
            remove_tree(repo, tree)
        return 0
    record.unlink(missing_ok=True)
    folder.mkdir(parents=True, exist_ok=True)
    remove_tree(repo, tree)
    if key is None:
        print(f"preflight: NOTICE: the plan commit {head[:12]} has no {CHECKER}. "
              "The plan is NOT CHECKED. Dispatch continues for compatibility. Adopt the checker.")
    else:
        git(repo, "worktree", "add", "-q", "--detach", str(tree), head)
        # -E -s: no PYTHON* variables and no user packages. The checker can import from its own directory.
        try:
            run = subprocess.run([sys.executable, "-E", "-s", "-B", CHECKER, f"plans/{plan}"], cwd=tree,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 timeout=minutes * 60)
        except subprocess.TimeoutExpired:
            raise Broken(f"{CHECKER} did not finish in {minutes} minutes") from None
        text = run.stdout.decode("utf-8", "replace").rstrip()
        if text:
            print(text)
        if run.returncode != 0:
            kind = "found a conflict" if run.returncode == 1 else "failed"
            print(f"preflight: {CHECKER} {kind} (exit {run.returncode}) at plan commit {head[:12]}")
            return 1 if run.returncode == 1 else 2
        print(f"preflight: passed at plan commit {head[:12]}")
    record.write_text(json.dumps(state) + "\n", encoding="utf-8")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) != 6:
        print(__doc__, file=sys.stderr)
        return 2
    repo, plan, work, head, session, minutes = argv
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    os.environ.pop("GIT_DIR", None)
    try:
        return preflight(repo, plan, Path(work).resolve(), head, session, float(minutes))
    except (Broken, OSError, ValueError) as err:
        print(f"preflight: checker error: {err}")
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

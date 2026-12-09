#!/usr/bin/env python3
"""Decide which retained step worktrees can start again. Both drivers use it. Read-only.

Usage: resume_step.py REPO PLAN WORK [ID]...
    REPO is the target repository, PLAN the plan name and WORK the work directory of the plan.
    Each ID has a retained worktree, and is not done, not blocked and not skipped in this run.

For each ID the tool compares the step file of the saved step base with the step file of the committed
plan head, and checks that the step is still eligible at the plan head. It does not use the copy of the
step file in the step worktree: a worker cannot authorize a change to its own contract.

Output: one line for each ID, with tab-separated fields: VERDICT, ID, MESSAGE.
    resume   The contract is equal and the step is eligible. MESSAGE is empty.
    defer    As `resume`, but the step clashes (path or lane) with a `resume` step. It runs later.
    held     The contract is equal, but the step is not eligible now (dependency or status).
    amended  The plan changed the contract after the step started, or removed the step.
A `held` or `amended` step must not start. Its worktree and branch stay as they are.
If the saved base cannot be read, the verdict is `resume`: the driver reports that setup error.
Exit 0 = lines printed. Exit 2 = bad arguments or the plan head cannot be read.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))  # `python -I` does not add it
import pick_step  # noqa: E402

CONTRACT_KEYS = (*pick_step.DRIVER_KEYS, "depends_on", "lane")
SET_KEYS = ("touches", "depends_on")  # the order of the items has no meaning


def git(repo: str, *args: str) -> str | None:
    """Return the output of a Git command, or None if it failed."""
    run = subprocess.run(["git", "-C", repo, *args], capture_output=True, encoding="utf-8", errors="replace")
    return run.stdout if run.returncode == 0 else None


def step_at(repo: str, plan: str, rev: str, sid: str) -> dict | None:
    text = git(repo, "show", f"{rev}:plans/{plan}/steps/{sid}.md")
    return None if text is None else pick_step.parse(text.replace("\r\n", "\n"))


def contract(meta: dict) -> dict:
    out = {k: pick_step.as_list(meta.get(k)) for k in CONTRACT_KEYS}
    for k in SET_KEYS:
        out[k] = sorted(set(out[k]))
    out["lane"] = [v for v in out["lane"] if v != "none"]
    return out


def saved_base(repo: str, plan: str, work: Path, sid: str) -> str:
    """The same rule as the drivers: the base record, else the merge base (older worktrees)."""
    try:
        base = (work / "base" / sid).read_text(encoding="utf-8").strip()
    except OSError:
        base = ""
    return base or (git(repo, "merge-base", f"refs/heads/step/{plan}/{sid}", f"refs/heads/plan/{plan}") or "").strip()


def check(repo: str, plan: str, work: Path, head: str, sid: str) -> tuple[str, str, dict]:
    """Return (verdict, message, step metadata at the plan head)."""
    base = saved_base(repo, plan, work, sid)
    step_head = (git(repo, "rev-parse", "-q", "--verify", f"refs/heads/step/{plan}/{sid}") or "").strip()
    revisions = f"step base {base[:12] or 'unknown'}, step head {step_head[:12] or 'unknown'}, plan head {head[:12]}"
    kept = f"The work stays in branch step/{plan}/{sid} and its worktree."
    now = step_at(repo, plan, head, sid)
    old = step_at(repo, plan, base, sid) if base else None
    if now is None:
        if old is None:
            return "resume", "", {}
        return "amended", (f"the plan no longer has this step. {revisions}. {kept} "
                           "Next: the orchestrator saves what it needs, then removes the worktree."), {}
    reasons = []
    changed = []
    if old is not None:
        before, after = contract(old), contract(now)
        changed = [k for k in CONTRACT_KEYS if before[k] != after[k]]
    if changed:
        reasons.append(f"the plan changed {', '.join(changed)} after the step started")
    if now.get("status") not in ("pending", "in_progress"):
        reasons.append(f"status is {now.get('status') or 'missing'}")
    waiting = [d for d in pick_step.as_list(now.get("depends_on"))
               if (step_at(repo, plan, head, d) or {}).get("status") != "done"]
    if waiting:
        reasons.append(f"dependency not done: {', '.join(waiting)}")
    if old is None or not reasons:
        return "resume", "", now
    if changed:
        verdict = "amended"
        action = ("Next: the orchestrator reconciles the step with the amended plan before it runs again. "
                  "Do not delete the worktree. This is not an operator gate.")
    else:
        verdict = "held"
        action = "Next: finish the dependency or correct the status on the plan branch, then run the loop again."
    return verdict, f"{'; '.join(reasons)}. {revisions}. {kept} {action}", now


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__, file=sys.stderr)
        return 2
    repo, plan, work, ids = argv[0], argv[1], Path(argv[2]), argv[3:]
    head = (git(repo, "rev-parse", "-q", "--verify", f"refs/heads/plan/{plan}") or "").strip()
    if not head:
        print("resume_step: cannot read the plan head", file=sys.stderr)
        return 2
    busy: list[dict] = []
    for sid in ids:
        verdict, message, meta = check(repo, plan, work, head, sid)
        if verdict == "resume":
            if any(pick_step.clash(meta, other) for other in busy):
                verdict = "defer"
            else:
                busy.append(meta)
        print(f"{verdict}\t{sid}\t{' '.join(message.split())}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

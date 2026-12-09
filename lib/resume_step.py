#!/usr/bin/env python3
"""Decide which retained step worktrees can start again, and reconcile an amended one. Both drivers use it.

Usage: resume_step.py REPO PLAN WORK [ID]...                                  (read-only)
       resume_step.py --inspect REPO PLAN WORK ID                             (read-only)
       resume_step.py --reconcile REPO PLAN WORK ID --plan-head SHA --reason TEXT
The drivers hold the driver lock for --reconcile. Do not call it without the lock.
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

--reconcile moves one stopped step to an amendment that is committed on the plan branch. It merges the
plan head into the step branch, so the worker's commits stay, and then writes the new step base. It does
not run a gate and it does not start a worker. The old step head stays in
refs/ralph/reconcile/PLAN/ID/SHA. The record is WORK/reconcile/ID.json. The attempt counter and the usage
ledger do not change. A refusal changes no branch, worktree or record. A run that stopped part way
completes on the next run of the same command. If the merge has a conflict, merge the plan head in the
step worktree by hand, commit, and run the command again. --inspect shows this state.
Exit 0 = reconciled (also if it was before). Exit 4 = reconciled and merged before, nothing to do.
Exit 11 = refused.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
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
        action = ("Next: the orchestrator reconciles the step with the amended plan before it runs again "
                  f"(driver option --reconcile or -Reconcile; look first with --reconcile-status {sid}). "
                  "Do not delete the worktree. This is not an operator gate.")
    else:
        verdict = "held"
        action = "Next: finish the dependency or correct the status on the plan branch, then run the loop again."
    return verdict, f"{'; '.join(reasons)}. {revisions}. {kept} {action}", now


class Refused(Exception):
    pass


def require(condition, message: str) -> None:
    if not condition:
        raise Refused(message)


def rev(repo: str, name: str) -> str:
    return (git(repo, "rev-parse", "-q", "--verify", f"{name}^{{commit}}") or "").strip()


def is_ancestor(repo: str, old: str, new: str) -> bool:
    return git(repo, "merge-base", "--is-ancestor", old, new) is not None


def read_attempts(work: Path, sid: str) -> int:
    try:
        return int((work / "attempts" / sid).read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return 0


def read_records(work: Path, sid: str) -> list[dict]:
    path = work / "reconcile" / f"{sid}.json"
    if not path.is_file():
        return []
    try:
        records = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        records = None
    require(isinstance(records, list), f"unreadable record: {path}")
    return records


def write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_name(path.name + ".new")
    draft.write_text(text, encoding="utf-8")
    os.replace(draft, path)


def save_records(work: Path, sid: str, records: list[dict]) -> None:
    write_atomic(work / "reconcile" / f"{sid}.json", json.dumps(records, indent=2) + "\n")


def finish(work: Path, sid: str, records: list[dict]) -> None:
    """The runtime updates that follow the Git change. Safe to repeat."""
    write_atomic(work / "base" / sid, records[-1]["new_base"] + "\n")
    records[-1]["state"] = "done"
    save_records(work, sid, records)


def check_graph(repo: str, plan: str, head: str) -> None:
    listing = git(repo, "ls-tree", "--name-only", head, f"plans/{plan}/steps/") or ""
    ids = [Path(p).stem for p in listing.splitlines() if p.endswith(".md")]
    left = {}
    for sid in ids:
        if sid.startswith("00-"):
            continue
        meta = step_at(repo, plan, head, sid)
        require(meta, f"invalid graph: step {sid} has no front matter")
        left[sid] = pick_step.as_list(meta.get("depends_on"))
        unknown = [d for d in left[sid] if d not in ids]
        require(not unknown, f"invalid graph: step {sid} depends on unknown step {', '.join(unknown)}")
    while left:
        free = [sid for sid, deps in left.items() if not any(d in left for d in deps)]
        require(free, f"invalid graph: dependency cycle in {', '.join(sorted(left))}")
        for sid in free:
            del left[sid]


def check_fanout(repo: str, plan: str, work: Path, base: str, head: str, sid: str) -> None:
    """A fanout child needs its recorded amendment. Reconciliation cannot replace that record."""
    records = []
    for path in sorted(work.parent.parent.glob(f"fanout/*/*/targets/{work.parent.name}.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise Refused(f"deferred: unreadable fanout record {path}") from None
        if data.get("child_plan") == plan:
            records.append(data)
    if not records and not rev(repo, f"refs/heads/rollout/{plan}"):
        return
    recorded = {a.get("commit") for data in records for a in data.get("amendments", [])}
    log = git(repo, "log", "--first-parent", "--format=%H", f"{base}..{head}", "--",
              f"plans/{plan}/steps/{sid}.md") or ""
    needed = []
    for commit in log.split():
        before, after = step_at(repo, plan, f"{commit}^", sid), step_at(repo, plan, commit, sid)
        if before is None or after is None or contract(before) != contract(after):
            needed.append(commit)
    missing = [c[:12] for c in needed if c not in recorded]
    require(records and needed and not missing,
            "deferred: this is a fanout child plan. First record the amendment with `fanout.py amend` "
            f"(not recorded: {', '.join(missing) or 'no fanout record found'})")


def merged_commit(repo: str, plan: str, sid: str, step_head: str, head: str) -> str:
    """Return a commit that has the worker's commits and the plan head. Changes no ref and no file."""
    if is_ancestor(repo, head, step_head):
        return step_head
    run = subprocess.run(["git", "-C", repo, "merge-tree", "--write-tree", "--name-only", "--no-messages",
                          step_head, head], capture_output=True, encoding="utf-8", errors="replace")
    lines = run.stdout.split()
    require(run.returncode != 1,
            f"merge conflict between step head and plan head in: {' '.join(lines[1:])}. Nothing changed. "
            f"Merge {head[:12]} in the step worktree by hand, commit, then run the same command again")
    require(run.returncode == 0 and lines, f"git merge-tree failed: {run.stderr.strip()}")
    commit = git(repo, "commit-tree", lines[0], "-p", step_head, "-p", head, "-m",
                 f"plan({plan}): reconcile {sid} with the amended plan")
    require(commit, "git commit-tree failed")
    return commit.strip()


def reconcile(repo: str, plan: str, work: Path, sid: str, plan_head: str, reason: str) -> tuple[int, str]:
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", sid), "bad step id")
    reason = reason.strip()
    require(reason and "\n" not in reason and len(reason) <= 300, "--reason must be one line of 1 to 300 characters")
    require(re.fullmatch(r"[0-9a-f]{7,40}", plan_head), "--plan-head must be a commit SHA (7 to 40 characters)")
    want = rev(repo, plan_head)
    require(want, f"unknown commit {plan_head}")
    head = rev(repo, f"refs/heads/plan/{plan}")
    require(head, "cannot read the plan head")
    records = read_records(work, sid)
    last = records[-1] if records else {}
    swt = work / "worktrees" / sid
    if not swt.is_dir():
        if last.get("new_base") == want and (step_at(repo, plan, head, sid) or {}).get("status") == "done":
            return 4, f"{sid} was reconciled to {want[:12]} and merged before. Nothing to do."
        raise Refused(f"no retained worktree for step {sid}")

    branch = f"refs/heads/step/{plan}/{sid}"
    current = (git(str(swt), "symbolic-ref", "-q", "HEAD") or "").strip()
    require(current == branch, f"the worktree is on {current or 'a detached HEAD'}, not on {branch}")
    step_head = rev(repo, branch)
    require(step_head and step_head == rev(str(swt), "HEAD"), "the worktree does not belong to this repository")
    require(not rev(str(swt), "MERGE_HEAD"), "a merge is in progress in the step worktree. Complete or abort it")
    dirty = git(str(swt), "status", "--porcelain", "--untracked-files=all")
    require(dirty == "", f"the step worktree has uncommitted changes: {' '.join((dirty or '').split())}")

    # An earlier run stopped after it changed Git: complete its runtime updates.
    if last.get("state") == "started" and is_ancestor(repo, last["new_head"], step_head):
        finish(work, sid, records)
    if last.get("state") == "done" and last.get("new_base") == want and saved_base(repo, plan, work, sid) == want:
        if check(repo, plan, work, head, sid)[0] == "resume":
            return 0, f"{sid} is already reconciled to {want[:12]}. Nothing changed."

    require(want == head, f"the plan head is {head[:12]}, not {want[:12]}. Review the new head first")
    edits = git(str(work / "worktrees" / "_plan"), "status", "--porcelain", "--", f"plans/{plan}")
    require(edits == "", "the plan worktree has uncommitted plan changes")
    base = saved_base(repo, plan, work, sid)
    require(base and rev(repo, base), "cannot read the step base")
    require(is_ancestor(repo, base, step_head), f"the step base {base[:12]} is not an ancestor of the step head")
    require(is_ancestor(repo, base, head), f"the step base {base[:12]} is not an ancestor of the plan head")
    old, now = step_at(repo, plan, base, sid), step_at(repo, plan, head, sid)
    require(old is not None, "the step base has no step file")
    require(now is not None, "the plan no longer has this step")
    require(contract(old) != contract(now), "the plan head has no amendment of this step. Nothing to reconcile")
    require(now.get("status") in ("pending", "in_progress"),
            f"status is {now.get('status') or 'missing'} at the plan head")
    require(now.get("gate"), "the amended step has no gate")
    check_graph(repo, plan, head)
    waiting = [d for d in pick_step.as_list(now.get("depends_on"))
               if (step_at(repo, plan, head, d) or {}).get("status") != "done"]
    require(not waiting, f"dependency not done: {', '.join(waiting)}")
    for other in sorted(p.name for p in (work / "worktrees").iterdir() if p.is_dir()):
        if other in ("_plan", sid):
            continue
        verdict, _, meta = check(repo, plan, work, head, other)
        require(not (verdict == "resume" and meta and pick_step.clash(now, meta)),
                f"the amended step overlaps the active step {other}. Finish that step first")
    check_fanout(repo, plan, work, base, head, sid)

    new_head = merged_commit(repo, plan, sid, step_head, head)
    merged = step_at(repo, plan, new_head, sid)
    require(merged is not None and contract(merged) == contract(now),
            "the step branch changes its own contract keys. Only the plan branch can do that")

    # Changes start here. The base record stays old until the Git change is complete.
    keep = f"refs/ralph/reconcile/{plan}/{sid}/{step_head[:12]}"
    require(git(repo, "update-ref", keep, step_head) is not None, f"cannot write {keep}")
    write_atomic(work / "base" / sid, base + "\n")
    attempts = read_attempts(work, sid)
    records.append({"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "state": "started", "step": sid,
                    "reason": reason, "old_base": base, "new_base": head, "old_head": step_head,
                    "new_head": new_head, "kept_ref": keep, "previous_attempts": attempts})
    save_records(work, sid, records)
    if new_head != step_head:
        require(git(str(swt), "merge", "--ff-only", "-q", new_head) is not None,
                "cannot update the step worktree. Look with --reconcile-status")
    finish(work, sid, records)
    return 0, (f"reconciled {sid}: step base {base[:12]} -> {head[:12]}, step head {step_head[:12]} -> "
               f"{new_head[:12]}, previous attempts {attempts}. The old head stays in {keep}.")


def inspect(repo: str, plan: str, work: Path, sid: str) -> None:
    """Print the state of one step. Read-only."""
    head = rev(repo, f"refs/heads/plan/{plan}")
    swt = work / "worktrees" / sid
    print(f"step: {sid}")
    print(f"plan head: {head or 'unknown'}")
    print(f"step head: {rev(repo, f'refs/heads/step/{plan}/{sid}') or 'none'}")
    print(f"step base: {(saved_base(repo, plan, work, sid) if swt.is_dir() else '') or 'none'}")
    print(f"worktree: {swt if swt.is_dir() else 'none'}")
    if swt.is_dir():
        changes = (git(str(swt), "status", "--porcelain", "--untracked-files=all") or "").splitlines()
        print(f"uncommitted changes: {len(changes)}")
        for line in changes:
            print(f"  {line}")
        verdict, message, _ = check(repo, plan, work, head, sid)
        print(f"verdict: {verdict} {' '.join(message.split())}".rstrip())
    print(f"attempts: {read_attempts(work, sid)}")
    print(f"records: {json.dumps(read_records(work, sid))}")


def command(argv: list[str]) -> int:
    mode, rest = argv[0], argv[1:]
    try:
        if mode == "--inspect" and len(rest) == 4:
            inspect(rest[0], rest[1], Path(rest[2]), rest[3])
            return 0
        if mode == "--reconcile" and len(rest) == 8 and rest[4] == "--plan-head" and rest[6] == "--reason":
            code, message = reconcile(rest[0], rest[1], Path(rest[2]), rest[3], rest[5], rest[7])
            print(f"reconcile: {message}")
            return code
    except Refused as err:
        print(f"reconcile: REFUSED: {err}")
        return 11
    print(__doc__, file=sys.stderr)
    return 2


def main(argv: list[str]) -> int:
    if argv and argv[0].startswith("--"):
        return command(argv)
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

#!/usr/bin/env python3
"""Read and pick plan steps. Standard library only.

Commands:
  pick_step.py ready PLAN_DIR [--max N] [--active ID,ID] [--skip ID,ID]
      Print one JSON line for each ready step to start now (at most N). A step is ready when
      its status is `pending` and every `depends_on` step is `done`. Steps in --active (already
      running or being resumed) count as busy: a new step must not touch the same files.
      Steps in --skip are not started (for example an operator step that waits in this run).
  pick_step.py explain PLAN_DIR --max N [--active ID,ID] [--skip ID,ID]
      Preview the batch that `ready` selects, with a reason for each step. Read-only: it reads the
      step files and runs nothing (no gate, no `run` command, no checker, no Git). N is 1 or more.
      Exit 0 = report printed. Exit 2 = bad arguments, bad plan path or unreadable step file.
      Output is one JSON object. Its keys:
        schema          Format version (1).
        max             N.
        selected        Ids that `ready` prints for the same arguments, in the same order.
        active          The --active ids. Each one uses a slot, also if it has no step file.
        unknown_active  --active ids with no step file. unknown_skip: the same for --skip.
        steps           One object for each step file, in picker order: `id`, `file`, `status`,
                        `agent` ("operator" = a person does the step) and `reason`. A step has
                        one reason: the first that applies in this list.
          already_active      The step is in --active.
          template            The id starts with `00-`.
          skipped             The step is in --skip.
          status_ineligible   The status is not `pending`.
          dependency_pending  `waiting_on` lists each dependency that is not done (`step`,
                              `status`; status null = no such step file).
          overlapping_path    The step clashes with an active or selected step. `blockers` lists
          shared_lane         each clash: `step`, `kind` ("path" or "lane") and `paths` (this
                              step's pattern, then the other pattern) or `lane`. The first
                              blocker sets the reason.
          capacity_reached    The step can run, but no slot is free.
          selected            The step is in the batch.
        checker         The canonical checker of the repository: `path`, `present`, `root`,
                        `command` (run it in `root`) and `note`. `present` false = adoption gap.
        model           The limit of the preview: one batch, declared constraints only.
  pick_step.py summary PLAN_DIR
      Print counts. Exit 0 = all done, 10 = work remains, 11 = blocked and nothing can run,
      12 = only operator steps can run (waiting for operator).
  pick_step.py waiting PLAN_DIR     Print the ids of ready operator steps, one a line.
  pick_step.py field FILE KEY       Print one front-matter value (a list prints one item a line).
  pick_step.py set FILE KEY VALUE   Set one scalar front-matter key.
  pick_step.py same SPEC FILE
      Compare the driver-owned keys (gate, touches, agent, fallback, run, test_level) of two step files.
      Exit 0 if they are equal. Else print the changed keys and exit 1.
  pick_step.py scope WORKTREE BASE SPEC STEP_FILE
      List the paths changed in WORKTREE since commit BASE (committed, staged, unstaged and
      untracked). A path is allowed if it matches a `touches` entry of SPEC (the same glob rules
      as scripts/check_plan.py), is STEP_FILE, or is a generated index file. Print the allowed
      paths with uncommitted changes (the paths to stage) on stdout, one a line. Print each
      path that is not allowed on stderr and exit 1.
"""
from __future__ import annotations

import fnmatch
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path


DRIVER_KEYS = ("gate", "touches", "agent", "fallback", "run", "test_level")
INDEX_FILES = ("memory/AGENTS.md", "plans/AGENTS.md", "scripts/AGENTS.md")
CHECKER = "scripts/plan_preflight.py"
MODEL_NOTE = ("One batch from declared constraints only (status, depends_on, touches, lane, slots). "
              "It does not predict gate results, later batches, agent availability or undeclared shared files.")


def unquote(v: str) -> str:
    v = v.strip()
    return v[1:-1] if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'" else v


def parse(text: str) -> dict:
    if not text.startswith("---\n"):
        return {}
    end = text.find("\n---", 4)
    if end == -1:
        return {}
    data: dict = {}
    key = None
    for raw in text[4:end].split("\n"):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        item = re.match(r"^\s+-\s+(.*)$", raw)
        if item and key:
            data.setdefault(key, []).append(unquote(item.group(1)))
            continue
        pair = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", raw)
        if not pair:
            continue
        key, value = pair.group(1), pair.group(2).strip()
        if value == "":
            data[key] = []
        elif value.startswith("[") and value.endswith("]"):
            inner = value[1:-1].strip()
            data[key] = [unquote(v) for v in inner.split(",")] if inner else []
        else:
            data[key] = unquote(value)
    return data


def as_list(v) -> list[str]:
    if isinstance(v, list):
        return [str(x) for x in v if str(x)]
    return [str(v)] if v else []


def overlaps(a: str, b: str) -> bool:
    a, b = a.rstrip("/"), b.rstrip("/")
    if a == b or fnmatch.fnmatch(a, b) or fnmatch.fnmatch(b, a):
        return True
    stem = lambda g: re.split(r"[*?\[]", g)[0].rstrip("/")  # noqa: E731
    sa, sb = stem(a), stem(b)
    return bool(sa and sb and (sa == sb or sa.startswith(sb + "/") or sb.startswith(sa + "/")))


def clash(x: dict, y: dict) -> bool:
    if any(overlaps(a, b) for a in as_list(x.get("touches")) for b in as_list(y.get("touches"))):
        return True
    lane = x.get("lane")
    return bool(lane and lane != "none" and lane == y.get("lane"))


def load(plan_dir: Path) -> dict[str, dict]:
    steps = {}
    for p in sorted((plan_dir / "steps").glob("*.md")):
        meta = parse(p.read_text(encoding="utf-8"))
        meta["_file"] = str(p)
        steps[p.stem] = meta
    return steps


def done(steps, sid) -> bool:
    return steps.get(sid, {}).get("status") == "done"


def is_operator(meta: dict) -> bool:
    return meta.get("agent") == "operator"


def ready_now(steps: dict, meta: dict) -> bool:
    return meta.get("status") == "pending" and all(done(steps, d) for d in as_list(meta.get("depends_on")))


def id_list(args: list[str], flag: str) -> list[str]:
    if flag not in args or args.index(flag) + 1 >= len(args):
        return []
    return [a for a in args[args.index(flag) + 1].split(",") if a]


def cmd_ready(plan_dir: Path, args: list[str]) -> int:
    limit = 1
    if "--max" in args:
        limit = int(args[args.index("--max") + 1])
    active, skip = id_list(args, "--active"), id_list(args, "--skip")
    steps = load(plan_dir)
    for sid, reason, _ in decide(steps, limit, active, skip):
        if reason != "selected":
            continue
        meta = steps[sid]
        print(json.dumps({"id": sid, "file": meta["_file"], "tier": meta.get("tier", ""),
                          "agent": agent_name(meta), "touches": as_list(meta.get("touches"))}))
    return 0


def agent_name(meta: dict) -> str:
    return meta.get("agent", "") if isinstance(meta.get("agent"), str) else ""


def blockers(meta: dict, busy: list[tuple[str, dict]]) -> list[dict]:
    """Name each clash of META with a busy step. It is empty only if `clash` is false for all."""
    found: list[dict] = []
    for other_id, other in busy:
        if not clash(meta, other):
            continue
        pair = next(([a, b] for a in as_list(meta.get("touches")) for b in as_list(other.get("touches"))
                     if overlaps(a, b)), None)
        if pair:
            found.append({"step": other_id, "kind": "path", "paths": pair})
        lane = meta.get("lane")
        if lane and lane != "none" and lane == other.get("lane"):
            found.append({"step": other_id, "kind": "lane", "lane": lane})
    return found


def decide(steps: dict, limit: int, active: list[str], skip: list[str]):
    """Yield (id, reason, details) for each step. `ready` and `explain` share these rules.
    A limit of 0 or less means no limit."""
    chosen = 0
    busy = [(a, steps[a]) for a in active if a in steps]
    for sid, meta in steps.items():
        details: dict = {}
        if sid in active:
            reason = "already_active"
        elif sid.startswith("00-"):
            reason = "template"
        elif sid in skip:
            reason = "skipped"
        elif meta.get("status") != "pending":
            reason = "status_ineligible"
        elif waiting := [d for d in as_list(meta.get("depends_on")) if not done(steps, d)]:
            reason = "dependency_pending"
            details["waiting_on"] = [{"step": d, "status": steps[d].get("status") if d in steps else None}
                                     for d in waiting]
        elif found := blockers(meta, busy):
            reason = "overlapping_path" if found[0]["kind"] == "path" else "shared_lane"
            details["blockers"] = found
        elif limit > 0 and chosen + len(active) >= limit:
            reason = "capacity_reached"
        else:
            reason = "selected"
            chosen += 1
            busy.append((sid, meta))
        yield sid, reason, details


def explain_args(args: list[str]) -> tuple[int, list[str], list[str]]:
    values: dict[str, str] = {}
    for i in range(0, len(args), 2):
        flag = args[i]
        if flag not in ("--max", "--active", "--skip") or flag in values or i + 1 >= len(args):
            raise ValueError(f"unknown, repeated or incomplete option: {flag}")
        values[flag] = args[i + 1]
    if not re.fullmatch(r"[0-9]+", values.get("--max", "")) or int(values["--max"]) < 1:
        raise ValueError("--max needs a job count of 1 or more")
    return int(values["--max"]), id_list(args, "--active"), id_list(args, "--skip")


def checker_info(plan_dir: Path) -> dict:
    """Look for the checker file. Never run it or import it."""
    plan = plan_dir.resolve()
    root = next((p for p in plan.parents if (p / ".git").exists()), None)
    if root is None and plan.parent.name == "plans":
        root = plan.parent.parent
    present = bool(root and (root / CHECKER).is_file())
    target = plan.relative_to(root).as_posix() if root else str(plan)
    if present:
        note = "Not run by this preview. Run the command to check the plan."
    else:
        note = "Adoption gap: the checker is missing. The preview is still available."
    return {"path": CHECKER, "present": present, "root": str(root) if root else None,
            "command": f"python3 {CHECKER} {shlex.quote(target)}", "note": note}


def cmd_explain(plan_dir: Path, args: list[str]) -> int:
    try:
        limit, active, skip = explain_args(args)
        if not (plan_dir / "steps").is_dir():
            raise ValueError(f"not a plan directory (no steps/): {plan_dir}")
        steps = load(plan_dir)
    except (OSError, ValueError) as err:
        print(f"explain: {err}", file=sys.stderr)
        return 2
    rows = [{"id": sid, "file": steps[sid]["_file"], "status": steps[sid].get("status"),
             "agent": agent_name(steps[sid]), "reason": reason, **details}
            for sid, reason, details in decide(steps, limit, active, skip)]
    print(json.dumps({
        "schema": 1,
        "max": limit,
        "selected": [r["id"] for r in rows if r["reason"] == "selected"],
        "active": active,
        "unknown_active": [a for a in active if a not in steps],
        "unknown_skip": [s for s in skip if s not in steps],
        "steps": rows,
        "checker": checker_info(plan_dir),
        "model": MODEL_NOTE,
    }, indent=2))
    return 0


def cmd_summary(plan_dir: Path) -> int:
    steps = {k: v for k, v in load(plan_dir).items() if not k.startswith("00-")}
    counts: dict[str, int] = {}
    for m in steps.values():
        counts[m.get("status", "?")] = counts.get(m.get("status", "?"), 0) + 1
    print(json.dumps(counts, sort_keys=True))
    if steps and all(m.get("status") == "done" for m in steps.values()):
        return 0
    runnable = any(
        not is_operator(m) and m.get("status") in ("pending", "in_progress")
        and all(done(steps, d) for d in as_list(m.get("depends_on")))
        for m in steps.values())
    if runnable:
        return 10
    return 12 if any(is_operator(m) and ready_now(steps, m) for m in steps.values()) else 11


def cmd_waiting(plan_dir: Path) -> int:
    steps = {k: v for k, v in load(plan_dir).items() if not k.startswith("00-")}
    for sid, meta in steps.items():
        if is_operator(meta) and ready_now(steps, meta):
            print(sid)
    return 0


def driver_keys(file: Path) -> dict:
    try:
        meta = parse(file.read_text(encoding="utf-8"))
    except OSError:
        meta = {}
    return {k: as_list(meta.get(k)) for k in DRIVER_KEYS}


def cmd_same(spec: Path, file: Path) -> int:
    a, b = driver_keys(spec), driver_keys(file)
    changed = [k for k in DRIVER_KEYS if a[k] != b[k]]
    for k in changed:
        print(k)
    return 1 if changed else 0


def git_paths(wt: Path, *args: str) -> list[str]:
    out = subprocess.run(["git", "-C", str(wt), *args], capture_output=True, check=True).stdout
    return [p for p in out.decode("utf-8", "surrogateescape").split("\0") if p]


def changed_paths(wt: Path, base: str) -> tuple[set[str], set[str]]:
    """Return (all paths changed since BASE, the subset with uncommitted changes)."""
    committed = set(git_paths(wt, "diff", "--name-only", "--no-renames", "-z", base, "HEAD"))
    pending = {e[3:] for e in git_paths(wt, "status", "--porcelain=v1", "-z", "--no-renames",
                                        "--untracked-files=all")}
    return committed | pending, pending


def cmd_scope(wt: Path, base: str, spec: Path, step_file: str) -> int:
    touches = as_list(parse(spec.read_text(encoding="utf-8")).get("touches"))
    bad = 0
    every, pending = changed_paths(wt, base)
    for path in sorted(every):
        ok = "\n" not in path and (path == step_file or path in INDEX_FILES
                                   or any(overlaps(path, t) for t in touches))
        if ok:
            if path in pending:
                print(path)
        else:
            print(f"outside touches: {path!r}" if "\n" in path else f"outside touches: {path}", file=sys.stderr)
            bad += 1
    return 1 if bad else 0


def cmd_field(file: Path, key: str) -> int:
    value = parse(file.read_text(encoding="utf-8")).get(key, "")
    print("\n".join(as_list(value)) if isinstance(value, list) else value)
    return 0


def cmd_set(file: Path, key: str, value: str) -> int:
    text = file.read_text(encoding="utf-8")
    end = text.find("\n---", 4)
    if not text.startswith("---\n") or end == -1:
        print("no front matter", file=sys.stderr)
        return 2
    head, rest = text[:end], text[end:]
    line = f"{key}: {json.dumps(value) if re.search(r'[:#\"]', value) or value == '' else value}"
    pat = re.compile(rf"^{re.escape(key)}:.*$", re.M)
    head = pat.sub(lambda _: line, head, count=1) if pat.search(head) else head + "\n" + line
    file.write_text(head + rest, encoding="utf-8")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    cmd, target = argv[0], Path(argv[1])
    if cmd == "ready":
        return cmd_ready(target, argv[2:])
    if cmd == "explain":
        return cmd_explain(target, argv[2:])
    if cmd == "summary":
        return cmd_summary(target)
    if cmd == "waiting":
        return cmd_waiting(target)
    if cmd == "same" and len(argv) == 3:
        return cmd_same(target, Path(argv[2]))
    if cmd == "scope" and len(argv) == 5:
        return cmd_scope(target, argv[2], Path(argv[3]), argv[4])
    if cmd == "field" and len(argv) == 3:
        return cmd_field(target, argv[2])
    if cmd == "set" and len(argv) == 4:
        return cmd_set(target, argv[2], argv[3])
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

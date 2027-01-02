#!/usr/bin/env python3
"""Read the raw output of one agent run. Append a record to the ledger. Print a usage block.

Usage: usage.py --agent claude|codex|copilot|other --out FILE --ledger FILE --rc N --seconds N
                [--step ID] [--tier T] [--model M] [--effort E] [--head-before SHA] [--cwd DIR]
                [--route R] [--attempt N] [--attempt-id ID]
       usage.py --record-gate pass|fail --ledger FILE --step ID [--route R] [--attempt N] [--attempt-id ID]
       usage.py --record start|outcome --ledger FILE --step ID [--route R] [--attempt N] [--attempt-id ID]
                [--launched true|false] [--stage S] [--disposition D] [--worker-exit N] [--worker-timeout true|false]
                [--gate pass|fail|none] [--gate-exit N] [--gate-timeout true|false] [--changed-keys K,K]
                [--merged-head SHA] [--elapsed N] [--reason WORD]

Each run line has `route`, `attempt` and `gate` (`none` until the gate runs). The mode
--record-gate appends a short line {kind: gate, step, route, attempt, gate} after the gate ran.
Old ledger lines without these fields stay valid.

Attempt records (a launch line has no `kind`; these lines have one):
- {kind: start} is written before the driver starts a worker. {kind: outcome} is the terminal record.
- `attempt_id` is unique for each launch. It connects the start, launch, gate and outcome lines. The attempt
  number can repeat (reset, reopened step). A start without an outcome means the result is unknown.
- `stage` is where the driver saw the attempt end: executor, contract, gate, scope, secret-guard, merge,
  operator, route or setup. `disposition` is merged, failed, escalated, limit, wait, unavailable or
  unconfirmed. `escalated` means that the driver stopped the retries (lib/retry.py). It has `reason`, one
  of worker-blocked, no-progress, timeout-no-progress, unchanged-repeat or script-unchanged. An old record
  has no `reason`.
- `launched` is false for an operator check, an unavailable route and a setup error: no worker started.
- `worker_exit` is the exit code of the model or script command. `gate_exit` is the exit code of the gate.
  A fact that the driver did not see is null. The records have no logs, prompts, file contents or paths.
The mode --record prints the attempt identity. It makes one if --attempt-id is empty.
--gate-ms N (with --record-gate or --record outcome) adds `gate_ms`, the duration of the gate. Old lines have none.
       usage.py --record-evidence --record-gate pass|fail --work DIR --step ID --plan P --tree T --tree-after T
                [--committed-tree T --step-file REL] --gate-text TEXT --gate-exit N --gate-timeout true|false
                --gate-ms N --peers ID,ID --cwd DIR [--spec-commit SHA] [--route R] [--attempt N] [--attempt-id ID]
The mode --record-evidence writes one record (kind gate, level focused) to evidence.jsonl in DIR. See lib/evidence.py.
       usage.py --levels-preflight --repo REPO --commit SHA
The mode --levels-preflight checks test-levels.toml of the plan commit. Exit 0 = valid, 3 = no file (it prints the
notice line), 1 = invalid (it prints the reasons).
       usage.py --escalate --repo REPO --commit SHA --work DIR --plan P --step ID --cwd STEPDIR --step-file REL
                [--test-level regression|full] [--shell bash|pwsh] [--default-timeout MIN] [--peers ID,ID]
                [--route R] [--attempt N] [--attempt-id ID]
The mode --escalate runs the owed level before a merge (design: plans/archive/test-scheduling/design.md). It reads the declaration
from the plan commit SHA and never from STEPDIR. It decides the owed level (lib/levels.py) from the changed paths of
STEPDIR and from --test-level. If the step owes only the focused level, it prints nothing and exits 0. Else it runs
the commands of the level in STEPDIR, with the timeout of the level, writes logs/check-<step>-<level>.out in DIR and
writes one record of kind escalation to evidence.jsonl. With a rule that has compare_ids, it also gets the test IDs
of the base tree (a fresh record, or one run in a scratch worktree) and of the step tree, and compares them with
lib/suite_ids.py and plans/<plan>/retired-tests.tsv of the plan commit. A difference or unknown IDs fail the check.
It prints one line. Exit 0 = passed or nothing owed, 1 = the check failed, 2 = the declaration is invalid or a tool
failed (also a failure of the attempt).

Prints the usage block (never the prompt) to stdout. The last line is `outcome: recorded|limit`.
Cost: claude gives USD. copilot gives AI credits (USD is an estimate). codex gives tokens only.
Ported from the loop driver of an earlier project; it handles the real JSON of each CLI.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import pathlib
import platform
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def append_line(ledger: str, rec: dict) -> None:
    """Append one record. Start a new line first if an interrupted writer left a partial line."""
    prefix = ""
    try:
        with open(ledger, "rb") as f:
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":
                prefix = "\n"
    except OSError:  # no file yet, or an empty file
        pass
    with open(ledger, "a", encoding="utf-8") as f:
        f.write(prefix + json.dumps(rec, ensure_ascii=False) + "\n")


def flag(v: str) -> bool | None:
    return None if not v else v == "true"


def git(cwd: str, *a: str) -> str:
    try:
        return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True).stdout.strip()
    except OSError:
        return ""


def tree_paths(cwd: str, old: str, new: str) -> list[str]:
    """Paths that differ between two trees."""
    return [p for p in git(cwd, "diff", "--name-only", "--no-renames", old, new).splitlines() if p]


def record_evidence(a: argparse.Namespace) -> int:
    """Write one evidence record of kind gate and level focused (lib/evidence.py has the format).

    `exact` is false if the tree changed while the gate ran (--tree-after differs from --tree), if a tree is
    unknown, or if the committed tree (--committed-tree) differs from the checked tree in more than the step file."""
    import hashlib
    import platform
    import sys
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import evidence

    paths: list[str] = []
    exact = bool(a.tree) and bool(a.tree_after) and a.tree == a.tree_after
    if a.tree and a.tree_after and a.tree != a.tree_after:
        paths += tree_paths(a.cwd, a.tree, a.tree_after)
    if a.tree and a.committed_tree:
        paths += [p for p in tree_paths(a.cwd, a.tree, a.committed_tree) if p != a.step_file]
    paths = sorted(set(paths))
    if paths:
        exact = False
    timeout = a.gate_timeout == "true"
    exit_code = a.gate_exit
    result = "timeout" if timeout else ("pass" if a.record_gate == "pass" else "fail")
    try:
        load = round(os.getloadavg()[0], 2)
    except (AttributeError, OSError):
        load = None
    rec: dict = {
        "kind": "gate", "level": "focused", "plan": a.plan, "step": a.step, "tree": a.tree, "exact": exact,
        "commit": git(a.cwd, "rev-parse", "HEAD"), "spec_commit": a.spec_commit,
        "command_digest": hashlib.sha256(a.gate_text.encode("utf-8")).hexdigest(), "result": result,
        "commands": [{"exit": exit_code, "ms": a.gate_ms, "timeout": timeout}],
        "conditions": {"peers": [p for p in a.peers.split(",") if p], "load1": load, "exclusive": False,
                       "platform": f"{platform.system().lower()}-{platform.machine().lower()}"},
        "route": a.route, "attempt": a.attempt}
    if a.attempt_id:
        rec["attempt_id"] = a.attempt_id
    if paths:
        rec["paths"] = paths[:50]
    try:
        evidence.write_record(a.work, rec)
    except (evidence.Bad, OSError) as exc:
        print(f"usage: evidence record not written: {exc}", file=sys.stderr)
        return 1
    print("exact" if exact else "inexact " + (",".join(paths[:5]) or "unknown tree"))
    return 0


HERE = pathlib.Path(__file__).resolve().parent


def declaration_at(repo: str, commit: str):
    """Return the bytes of test-levels.toml in COMMIT, or None if the commit has no such file."""
    run = subprocess.run(["git", "-C", repo, "show", f"{commit}:test-levels.toml"], capture_output=True)
    return run.stdout if run.returncode == 0 else None


def load_declaration(levels, raw: bytes, folder: str):
    """Write RAW as test-levels.toml in FOLDER and check it. Return (path, data). Raise ValueError if invalid."""
    import tomllib
    path = pathlib.Path(folder) / levels.DECLARATION
    path.write_bytes(raw)
    try:
        return path, levels.load(path)
    except (levels.Invalid, tomllib.TOMLDecodeError, OSError, UnicodeDecodeError) as exc:
        raise ValueError(str(exc)) from exc


def levels_preflight(a: argparse.Namespace) -> int:
    sys.path.insert(0, str(HERE))
    import levels
    raw = declaration_at(a.repo, a.commit)
    if raw is None:
        print(f"levels: NOTICE: no test-levels.toml at {a.commit[:12]}. The plan head is NOT ACCEPTED by the driver.")
        return 3
    with tempfile.TemporaryDirectory(prefix="levels-decl-") as tmp:
        try:
            load_declaration(levels, raw, tmp)
        except ValueError as exc:
            print(f"levels: INVALID test-levels.toml at {a.commit[:12]}:\n{exc}")
            return 1
    return 0


def run_commands(cwd: str, log: pathlib.Path, commands: list, shell: str, minutes: float,
                 *, ends: list[int] | None = None) -> tuple[list, str]:
    """Run the commands of a level in order, in CWD. Output goes to LOG. Stop at the first failure.

    Return ([{exit, ms, timeout}], result) with the result pass, fail, timeout or error. The timeout is for the level."""
    argv = (["pwsh", "-NoProfile", "-Command"] if shell == "pwsh" else ["bash", "-c"])
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    deadline = time.monotonic() + minutes * 60
    done: list = []
    result = "pass"
    with open(log, "wb") as out:
        for command in commands:
            out.write(f"$ {command}\n".encode("utf-8"))
            out.flush()
            start, timed_out, code = time.monotonic(), False, 0
            left = deadline - start
            try:
                if left <= 0:
                    raise subprocess.TimeoutExpired(command, 0)
                proc = subprocess.Popen([*argv, command], cwd=cwd, stdin=subprocess.DEVNULL, stdout=out,
                                        stderr=subprocess.STDOUT, env=env, start_new_session=os.name != "nt")
                try:
                    code = proc.wait(timeout=left)
                except subprocess.TimeoutExpired:
                    if os.name == "nt":
                        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
                    else:
                        os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
                    raise
            except subprocess.TimeoutExpired:
                timed_out, code = True, 124
            except OSError as exc:
                out.write(f"cannot start the command: {exc.strerror}\n".encode("utf-8"))
                done.append({"exit": 127, "ms": 0, "timeout": False})
                return done, "error"
            if ends is not None:
                # Only the runner knows the boundary. A command can print a line that starts with "$ ".
                ends.append(out.tell())
            done.append({"exit": code, "ms": int((time.monotonic() - start) * 1000), "timeout": timed_out})
            if timed_out or code != 0:
                result = "timeout" if timed_out else "fail"
                break
    return done, result


def collect_ids(cwd: str, spec: str, log: pathlib.Path, store: pathlib.Path, *, ends=None):
    """Return ({passed, failed, skipped, duplicate, digest}, "") or (None, reason) if the IDs are unknown."""
    fmt, _, source = spec.partition(":")
    store.parent.mkdir(parents=True, exist_ok=True)
    boundary = (["--command-ends", ",".join(map(str, ends))] if fmt == "unittest-verbose" and ends else [])
    run = subprocess.run([sys.executable, "-I", str(HERE / "suite_ids.py"), "collect", fmt,
                          str(log) if fmt in ("unittest-verbose", "pytest-verbose") else source, "--out", str(store), *boundary],
                         cwd=cwd, capture_output=True, text=True)
    if run.returncode != 0:
        return None, ((run.stderr or run.stdout).strip().splitlines() or ["unreadable report"])[-1]
    m = {k: v for k, v in (p.split("=", 1) for p in run.stdout.split() if "=" in p)}
    try:
        return {"passed": int(m["pass"]), "failed": int(m["fail"]) + int(m["error"]), "skipped": int(m["skip"]),
                "duplicate": int(m["duplicates"]), "digest": m["sha256"]}, ""
    except (KeyError, ValueError):
        return None, "unreadable summary of suite_ids.py"


def level_record(a, kind_role: str, level: str, tree: str, tree_after: str, cwd: str, digests: tuple, commands: list,
                 result: str, ids, rule: str, compare=None) -> None:
    import evidence
    try:
        load = round(os.getloadavg()[0], 2)
    except (AttributeError, OSError):
        load = None
    rec = {"kind": "escalation", "role": kind_role, "level": level, "plan": a.plan, "step": a.step, "tree": tree,
           "exact": bool(tree) and tree == tree_after, "commit": git(cwd, "rev-parse", "HEAD"),
           "spec_commit": a.commit, "command_digest": digests[0], "declaration_digest": digests[1],
           "result": result, "commands": commands, "ids": ids, "rule": rule,
           "conditions": {"peers": [p for p in a.peers.split(",") if p], "load1": load, "exclusive": False,
                          "platform": f"{platform.system().lower()}-{platform.machine().lower()}"},
           "route": a.route, "attempt": a.attempt}
    if compare:
        rec["compare"] = compare
    if a.attempt_id:
        rec["attempt_id"] = a.attempt_id
    try:
        evidence.write_record(a.work, rec)
    except (evidence.Bad, OSError) as exc:
        print(f"usage: evidence record not written: {exc}", file=sys.stderr)


def base_ids(a, levels, lv, level, base_tree, digests, logs, rule):
    """Test IDs and command times of the base tree. Return (list file, command times, fresh, reason)."""
    import evidence
    store = pathlib.Path(a.work) / "ids" / f"{base_tree}-{level}.tsv"
    want = {"tree": base_tree, "level": level, "command_digest": digests[0], "declaration_digest": digests[1]}
    verdict, _, rec = evidence.verdict(a.work, want)
    if (verdict == "fresh" and rec and isinstance(rec.get("ids"), dict) and store.is_file()
            and hashlib.sha256(store.read_bytes()).hexdigest() == rec["ids"].get("digest")):
        return store, [c.get("ms") for c in rec.get("commands") or []], True, ""
    folder = pathlib.Path(a.work) / "escalation" / f"{a.step}-base"
    subprocess.run(["git", "-C", a.repo, "worktree", "remove", "--force", str(folder)], capture_output=True)
    shutil.rmtree(folder, ignore_errors=True)
    subprocess.run(["git", "-C", a.repo, "worktree", "prune"], capture_output=True)
    folder.parent.mkdir(parents=True, exist_ok=True)
    made = subprocess.run(["git", "-C", a.repo, "worktree", "add", "-q", "--detach", str(folder), a.commit],
                          capture_output=True, text=True)
    if made.returncode != 0:
        return None, [], False, "cannot make the base worktree"
    try:
        log = logs / f"check-{a.step}-{level}-base.out"
        ends = []
        commands, result = run_commands(str(folder), log, lv["commands"], a.shell, a.minutes, ends=ends)
        after = evidence.tree_of(folder)
        ids, why = (collect_ids(str(folder), lv["ids"], log, store, ends=ends) if result == "pass" else (None, "the base run failed"))
        level_record(a, "base", level, base_tree, after, str(folder), digests, commands, result, ids, rule)
        if ids is None:
            return None, [c["ms"] for c in commands], False, f"unknown IDs of the base tree: {why}"
        return store, [c["ms"] for c in commands], False, ""
    finally:
        subprocess.run(["git", "-C", a.repo, "worktree", "remove", "--force", str(folder)], capture_output=True)
        shutil.rmtree(folder, ignore_errors=True)
        subprocess.run(["git", "-C", a.repo, "worktree", "prune"], capture_output=True)


def escalate(a: argparse.Namespace) -> int:
    sys.path.insert(0, str(HERE))
    import evidence
    import levels
    raw = declaration_at(a.repo, a.commit)
    if raw is None:
        return 0   # a target without the declaration works as before
    if a.test_level not in ("", "regression", "full"):
        print(f"escalation check FAILED (test_level '{a.test_level}' is not regression or full)")
        return 2
    with tempfile.TemporaryDirectory(prefix="levels-decl-") as tmp:
        try:
            decl, data = load_declaration(levels, raw, tmp)
        except ValueError as exc:
            print(f"escalation check FAILED (test-levels.toml at {a.commit[:12]} is invalid: {exc.splitlines()[0]})")
            return 2
        base_tree = git(a.repo, "rev-parse", f"{a.commit}^{{tree}}")
        tree = evidence.tree_of(a.cwd)
        changed = [p for p in tree_paths(a.cwd, base_tree, tree) if p != a.step_file]
        owed = levels.owed(data, decl, changed, a.test_level or None)
        if owed["level"] == "focused":
            return 0
        level, rule = owed["level"], owed["rule"]
        if level not in data["levels"]:
            level = "full"   # the stronger level, if the declaration has no regression level
        lv = data["levels"][level]
        a.minutes = float(lv.get("timeout_minutes") or a.default_timeout)
        digests = (levels.commands_digest(lv), hashlib.sha256(raw).hexdigest())
        logs = pathlib.Path(a.work) / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        log = logs / f"check-{a.step}-{level}.out"
        shown = f"{level} level, rule {rule}"
        ends = []
        commands, result = run_commands(a.cwd, log, lv["commands"], a.shell, a.minutes, ends=ends)
        tree_after = evidence.tree_of(a.cwd)
        ids, why, compare, reason = None, "", None, ""
        if result == "pass" and lv.get("ids"):
            ids, why = collect_ids(a.cwd, lv["ids"], log, pathlib.Path(a.work) / "ids" / f"{tree}-{level}.tsv",
                                   ends=ends)
        if result != "pass":
            last = commands[-1] if commands else {}
            reason = ("timeout" if result == "timeout" else f"command {len(commands)} exit {last.get('exit')}")
        elif owed["compare_ids"]:
            compare = {"result": "unknown", "base_ms": [], "step_ms": [c["ms"] for c in commands], "base_fresh": False}
            if not lv.get("ids"):
                reason = "unknown IDs: the level has no ids source"
            elif ids is None:
                reason = f"unknown IDs of the step tree: {why}"
            else:
                before, base_ms, fresh, why = base_ids(a, levels, lv, level, base_tree, digests, logs, rule)
                compare.update(base_ms=base_ms, base_fresh=fresh)
                if before is None:
                    reason = why
                else:
                    cmd = [sys.executable, "-I", str(HERE / "suite_ids.py"), "compare", str(before),
                           str(pathlib.Path(a.work) / "ids" / f"{tree}-{level}.tsv")]
                    retired = subprocess.run(["git", "-C", a.repo, "show",
                                              f"{a.commit}:plans/{a.plan}/retired-tests.tsv"], capture_output=True)
                    retired_file = pathlib.Path(tmp) / "retired-tests.tsv"
                    if retired.returncode == 0:
                        retired_file.write_bytes(retired.stdout)
                        cmd += ["--retired", str(retired_file)]
                    cmp_run = subprocess.run(cmd, capture_output=True, text=True)
                    with open(log, "a", encoding="utf-8") as f:
                        f.write(f"$ suite_ids.py compare (base tree, step tree)\n{cmp_run.stdout}{cmp_run.stderr}")
                    compare["result"] = {0: "equal", 1: "different"}.get(cmp_run.returncode, "unknown")
                    if cmp_run.returncode != 0:
                        first = next((x for x in cmp_run.stdout.splitlines() if not x.startswith("NEW ")), "")
                        reason = (f"test IDs differ ({first})" if cmp_run.returncode == 1
                                  else "unknown IDs (the comparison could not read a list)")
            if reason:
                result = "fail"
        level_record(a, "step", level, tree, tree_after, a.cwd, digests, commands, result, ids, rule, compare)
        if reason:
            print(f"escalation check FAILED ({shown}: {reason}; see logs/{log.name})")
            return 1
        print(f"escalation check passed ({shown})")
        return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--ledger", default="")
    ap.add_argument("--rc", type=int, default=0)
    ap.add_argument("--seconds", type=int, default=0)
    ap.add_argument("--step", default="")
    ap.add_argument("--tier", default="")
    ap.add_argument("--model", default="")
    ap.add_argument("--effort", default="")
    ap.add_argument("--head-before", default="")
    ap.add_argument("--cwd", default=".")
    ap.add_argument("--route", default="")
    ap.add_argument("--attempt", type=int, default=0)
    ap.add_argument("--record-gate", choices=("pass", "fail"), default="")
    ap.add_argument("--attempt-id", default="")
    ap.add_argument("--record", choices=("start", "outcome"), default="")
    ap.add_argument("--launched", choices=("true", "false"), default="true")
    ap.add_argument("--stage", default="")
    ap.add_argument("--disposition", default="")
    ap.add_argument("--worker-exit", type=int, default=None)
    ap.add_argument("--worker-timeout", choices=("true", "false"), default="")
    ap.add_argument("--gate", choices=("pass", "fail", "none"), default="none")
    ap.add_argument("--gate-exit", type=int, default=None)
    ap.add_argument("--gate-timeout", choices=("true", "false"), default="")
    ap.add_argument("--changed-keys", default="")
    ap.add_argument("--merged-head", default="")
    ap.add_argument("--elapsed", type=int, default=None)
    ap.add_argument("--reason", default="")
    ap.add_argument("--gate-ms", type=int, default=None)
    ap.add_argument("--record-evidence", action="store_true")
    ap.add_argument("--work", default="")
    ap.add_argument("--plan", default="")
    ap.add_argument("--gate-text", default="")
    ap.add_argument("--tree", default="")
    ap.add_argument("--tree-after", default="")
    ap.add_argument("--committed-tree", default="")
    ap.add_argument("--step-file", default="")
    ap.add_argument("--spec-commit", default="")
    ap.add_argument("--peers", default="")
    ap.add_argument("--escalate", action="store_true")
    ap.add_argument("--levels-preflight", action="store_true")
    ap.add_argument("--repo", default="")
    ap.add_argument("--commit", default="")
    ap.add_argument("--test-level", default="")
    ap.add_argument("--shell", choices=("bash", "pwsh"), default="bash")
    ap.add_argument("--default-timeout", type=float, default=15)
    a = ap.parse_args()
    if a.levels_preflight or a.escalate:
        if not (a.repo and a.commit):
            ap.error("--repo and --commit are required")
        if a.levels_preflight:
            return levels_preflight(a)
        if not (a.work and a.plan and a.step and a.cwd != "." and a.step_file):
            ap.error("--escalate needs --work, --plan, --step, --cwd and --step-file")
        return escalate(a)
    if a.record_evidence:
        if not a.work:
            ap.error("--work is required with --record-evidence")
        return record_evidence(a)
    if not a.ledger:
        ap.error("--ledger is required")
    if a.record:
        attempt_id = a.attempt_id or uuid.uuid4().hex
        line = {"ts": now(), "kind": a.record, "attempt_id": attempt_id, "step": a.step, "route": a.route,
                "attempt": a.attempt, "launched": a.launched == "true"}
        if a.record == "outcome":
            line.update(stage=a.stage, disposition=a.disposition, worker_exit=a.worker_exit,
                        worker_timeout=flag(a.worker_timeout), gate=a.gate, gate_exit=a.gate_exit,
                        gate_timeout=flag(a.gate_timeout), elapsed_seconds=a.elapsed)
            if a.changed_keys:
                line["changed_keys"] = [k for k in a.changed_keys.split(",") if k]
            if a.merged_head:
                line["merged_head"] = a.merged_head[:12]
            if a.reason:
                line["reason"] = a.reason
            if a.gate_ms is not None:
                line["gate_ms"] = a.gate_ms
        append_line(a.ledger, line)
        print(attempt_id)
        return 0
    if a.record_gate:
        line = {"ts": now(), "kind": "gate", "step": a.step, "route": a.route, "attempt": a.attempt,
                "gate": a.record_gate}
        if a.gate_ms is not None:
            line["gate_ms"] = a.gate_ms
        if a.attempt_id:
            line["attempt_id"] = a.attempt_id
        append_line(a.ledger, line)
        return 0
    if not a.agent or not a.out:
        ap.error("--agent and --out are required unless --record or --record-gate is used")
    agent, rc = a.agent, a.rc

    rec: dict = {"ts": now(), "step": a.step, "agent": agent,
                 "route": a.route or agent, "attempt": a.attempt, "gate": "none", "exit_code": rc, "seconds": a.seconds, "tier": a.tier, "model_requested": a.model,
                 "effort_requested": a.effort, "cost_usd": None, "cost_est_usd": None, "ai_credits": None,
                 "tok_fresh_in": None, "tok_cache_read": None, "tok_cache_write": None, "tok_out": None,
                 "tok_reasoning": None, "api_calls": None}
    if a.attempt_id:
        rec["attempt_id"] = a.attempt_id
    reported: dict[str, int] = {}
    thread_id, result = "", ""
    errors: list[str] = []
    usage: dict = {}
    quota_error = False
    out = pathlib.Path(a.out)
    raw = out.read_text(encoding="utf-8", errors="replace") if out.exists() else ""

    if agent == "claude":
        try:
            data = json.loads(raw)
        except ValueError:
            data = {}
        if isinstance(data, dict):
            rec["cost_usd"] = data.get("total_cost_usd", data.get("cost_usd"))
            usage = data.get("usage") or {}
            for name, u in (data.get("modelUsage") or {}).items():
                reported[name] = int((u or {}).get("outputTokens") or 0)
            rec.update(tok_fresh_in=(usage.get("input_tokens") or 0) + (usage.get("cache_creation_input_tokens") or 0),
                       tok_cache_read=usage.get("cache_read_input_tokens"),
                       tok_cache_write=usage.get("cache_creation_input_tokens"),
                       tok_out=usage.get("output_tokens"), api_calls=data.get("num_turns"))
            result = str(data.get("result") or "")
            errors.append(result)
    else:
        for line in raw.splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if not isinstance(event, dict):
                continue
            et = event.get("type")
            if agent == "copilot":
                d = event.get("data") or {}
                if et in ("model.call_start", "model.call_final_result") and d.get("model"):
                    reported[d["model"]] = reported.get(d["model"], 0) + 1
                if et == "assistant.message" and not d.get("toolRequests"):
                    result = str(d.get("content") or "")
                elif et == "assistant.usage":
                    for key, field in (("input_tokens", "inputTokens"), ("output_tokens", "outputTokens")):
                        if isinstance(d.get(field), int):
                            usage[key] = usage.get(key, 0) + d[field]
                elif et == "session.usage_checkpoint":
                    snap = d.get("accountingSnapshot") or {}
                    mm = snap.get("modelMetrics") or {}
                    if mm:
                        t = dict.fromkeys(("in", "read", "write", "out", "reason", "calls"), 0)
                        reported = {}
                        for name, m in mm.items():
                            u = (m or {}).get("usage") or {}
                            t["in"] += u.get("inputTokens") or 0
                            t["read"] += u.get("cacheReadTokens") or 0
                            t["write"] += u.get("cacheWriteTokens") or 0
                            t["out"] += u.get("outputTokens") or 0
                            t["reason"] += u.get("reasoningTokens") or 0
                            t["calls"] += ((m or {}).get("requests") or {}).get("count") or 0
                            reported[name] = u.get("outputTokens") or 0
                        rec.update(tok_fresh_in=max(t["in"] - t["read"] - t["write"], 0), tok_cache_read=t["read"],
                                   tok_cache_write=t["write"], tok_out=t["out"], tok_reasoning=t["reason"],
                                   api_calls=t["calls"])
                        nano = snap.get("totalNanoAiu")
                        if isinstance(nano, (int, float)):
                            rec["ai_credits"] = round(nano / 1e9, 4)
                            rec["cost_est_usd"] = round(nano / 1e9 * 0.01, 4)  # 1 credit = $0.01 (estimate)
                        for entry in d.get("promptCacheBreakState") or []:
                            for mdl in (entry.get("models") or {}).values():
                                if mdl.get("reasoning_effort"):
                                    rec["effort_reported"] = mdl["reasoning_effort"]
                elif et == "session.error":
                    errors.append(str(d.get("message") or ""))
                    quota_error |= d.get("errorType") == "quota"
            elif et == "thread.started":
                thread_id = str(event.get("thread_id") or "")
            elif et == "turn.completed":
                usage = event.get("usage") or {}
                cached = usage.get("cached_input_tokens") or 0
                rec.update(tok_fresh_in=max((usage.get("input_tokens") or 0) - cached, 0), tok_cache_read=cached,
                           tok_cache_write=usage.get("cache_write_input_tokens"), tok_out=usage.get("output_tokens"),
                           tok_reasoning=usage.get("reasoning_output_tokens"))
            elif et == "item.completed":
                item = event.get("item") or {}
                if item.get("type") == "agent_message":
                    result = str(item.get("text") or "")
            elif et in ("error", "turn.failed"):
                errors.append(str(event.get("error") or event.get("message") or ""))

    if agent == "codex" and thread_id:  # codex --json never names the model; its session file does
        home = os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex")
        for f in glob.glob(os.path.join(home, "sessions", "**", f"rollout-*{thread_id}.jsonl"), recursive=True):
            text = pathlib.Path(f).read_text(encoding="utf-8", errors="replace")
            for m in re.finditer(r'"model":"([^"]+)"', text):
                reported[m.group(1)] = reported.get(m.group(1), 0) + 1
            eff = re.findall(r'"effort":"([^"]+)"', text)
            if eff:
                rec["effort_reported"] = eff[-1]

    primary = max(reported, key=reported.get) if reported else ""
    norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())  # noqa: E731
    rec["model_reported"] = primary
    rec["models_all"] = sorted(reported)
    rec["model_mismatch"] = bool(a.model) and (not primary or norm(a.model) not in norm(primary))

    errfile = pathlib.Path(str(out) + ".err")
    if rc and errfile.exists():
        errors.append(errfile.read_text(encoding="utf-8", errors="replace").strip())
    error_text = "\n".join(filter(None, errors))
    rec["result_tail"] = ((error_text if rc or quota_error else "") or result)[-300:]

    head_after = git(a.cwd, "rev-parse", "HEAD")
    if head_after and a.head_before and head_after != a.head_before:
        rec["commit"] = head_after[:12]
        stat = git(a.cwd, "diff", "--shortstat", a.head_before, head_after)
        for key, pat in (("files_changed", r"(\d+) files? changed"), ("lines_added", r"(\d+) insertions?"),
                         ("lines_deleted", r"(\d+) deletions?")):
            mm_ = re.search(pat, stat)
            rec[key] = int(mm_.group(1)) if mm_ else 0
    rec["usage_limited"] = quota_error or (rc != 0 and bool(re.search(
        r"\bhit your\b[^\n]{0,100}\blimit\b|\busage[_ ]limit[_ ]reached\b|rate limit|quota", error_text, re.I)))

    append_line(a.ledger, rec)

    spent = 0.0
    spent_est = 0.0
    for line in open(a.ledger, encoding="utf-8"):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        spent += float(r.get("cost_usd") or 0)
        spent_est += float(r.get("cost_usd") or r.get("cost_est_usd") or 0)

    def v(x):
        return "n/a" if x is None else x

    print(f"--- usage: step={a.step or '-'} agent={agent} ---")
    print(f"model: requested={a.model or 'cli-default'} reported={primary or 'NOT-REPORTED'}"
          + (f" also={','.join(m for m in sorted(reported) if m != primary)}" if len(reported) > 1 else "")
          + ("  MISMATCH" if rec["model_mismatch"] else ""))
    print(f"effort: requested={a.effort or 'default'} reported={rec.get('effort_reported', 'n/a')}  tier={a.tier or '-'}")
    print(f"time: {a.seconds}s  exit_code: {rc}  api_calls: {v(rec['api_calls'])}")
    print(f"tokens: fresh_in={v(rec['tok_fresh_in'])} cache_read={v(rec['tok_cache_read'])} "
          f"cache_write={v(rec['tok_cache_write'])} out={v(rec['tok_out'])} reasoning={v(rec['tok_reasoning'])}")
    print(f"cost: usd={v(rec['cost_usd'])} est_usd={v(rec['cost_est_usd'])} ai_credits={v(rec['ai_credits'])}")
    print(f"cumulative: usd={spent:.4f} usd_incl_estimates={spent_est:.4f}")
    if "commit" in rec:
        print(f"git: commit={rec['commit']} files={rec['files_changed']} +{rec['lines_added']} -{rec['lines_deleted']}")
    print(f"usage_limited: {str(rec['usage_limited']).lower()}")
    print("outcome: " + ("limit" if rec["usage_limited"] else "recorded"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

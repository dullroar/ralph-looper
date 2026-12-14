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

Prints the usage block (never the prompt) to stdout. The last line is `outcome: recorded|limit`.
Cost: claude gives USD. copilot gives AI credits (USD is an estimate). codex gives tokens only.
Ported from the loop driver of an earlier project; it handles the real JSON of each CLI.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import pathlib
import re
import subprocess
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
    a = ap.parse_args()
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

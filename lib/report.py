#!/usr/bin/env python3
"""Summarize usage ledgers by route and model: cost, time, tokens, gate passes and merges.

Usage: report.py [--ledger FILE]... [--work DIR] [--by plan|repo] [--format md|tsv|json] [--strict]

Without --ledger, the tool reads every `ledger.jsonl` under --work (default $RALPH_WORK, else ~/repo-work).
A run line has `route`, `attempt` and `gate`. A line with a `kind` is not a run line (see usage.py).
A malformed line is counted and reported. With --strict it is an error.
The output has no prompts, no paths and no user names.
Exit codes: 0 ok, 2 unreadable input (or a malformed line with --strict).

Identity. `attempt_id` connects the start, run, gate and outcome lines of one launch. Old lines have no
identity. An old gate line belongs to the last run line before it that has the same step, attempt number and
route and has no gate yet. The attempt number alone is not an identity: it repeats after a reset.

First table (`rows`). These fields count run lines. `first_pass_rate` is the gate pass rate of all run lines
with attempt number 1 and a known gate. A step can have more than one such line.

Attempt evidence (more fields in `rows`, and `totals`). A launch is a worker start: it has a start record, a
run line, or an outcome record with `launched: true`. A tracked launch has a start or outcome record.
- `legacy_launches`: no start and no outcome record. The merge result is unknown. The tool never infers it.
- `incomplete_outcomes`: a start record without an outcome record (interrupted, or still running).
- `unconfirmed_outcomes`: an outcome record that does not confirm a merge or a failure.
- `unknown_outcomes`: the sum of the three counts above.
A logical step is one step ID in one ledger. Its first launch is its first launch in ledger order. A reset or
a reopened step does not give a new first launch. A fallback launch is not a first launch.
- `first_launches`: logical steps whose first launch used this route and model.
- `first_gate_pass_rate` = `first_gate_passes` / `first_gate_observed`.
- `first_merge_rate` = `first_merges` / `first_merge_known`. Unknown outcomes are not in the denominator.
  A usage limit is a known outcome without a merge.
- `merged_steps`: logical steps with a verified merge by a worker. Each counts once. The route and model of
  the first launch that merged get the count.
- `launches_per_merged_step` (totals only) = `tracked_launches` / `merged_steps`. It includes the launches of
  steps that did not merge. A fallback splits the launches of one step between routes, so a route has no
  such ratio.
- `operator_merges`, `operator_waits`, `unavailable_routes`, `setup_failures`: outcome records without a
  launch. They are not in the launch counts. `operator_merges` counts logical steps. The others count records.
A rate or ratio with a zero denominator is null in JSON and `n/a` in md and tsv.

Gate time. The gate line and the outcome line can have `gate_ms`, the duration of the driver gate. The first table
has `gate_seconds_total` and `gate_seconds_median` for each route and model (`n/a` if no line has the field).
`gate_runs_timed` (JSON) counts the launches with a gate time. Old lines without the field stay valid.

Early stops (lib/retry.py). An outcome record with the disposition `escalated` and a `reason` is a launch that
ended in a stop of the retries. It is a known outcome without a merge.
- `escalated` (JSON) and the fourth table: the steps that were escalated, by reason. A step counts one time, with
  the reason of its last escalation. An old record without a reason counts as `unknown`.
- `attempts_by_number` (JSON) and the fifth table: for each attempt number, the launches and the verified merges.
The md and tsv formats print five tables with a blank line between them: runs, attempt evidence, totals,
escalated steps, attempts by number.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import statistics
import sys

EVIDENCE = ("launches", "tracked_launches", "legacy_launches", "incomplete_outcomes", "unconfirmed_outcomes",
            "unknown_outcomes", "first_launches", "first_gate_observed", "first_gate_passes",
            "first_merge_known", "first_merges", "merged_steps")
NOT_LAUNCHED = ("operator_merges", "operator_waits", "unavailable_routes", "setup_failures")
RUN_COLS = ["route", "model", "steps", "attempts", "first_pass_rate", "seconds_total", "seconds_median",
            "gate_seconds_total", "gate_seconds_median", "tokens_in", "tokens_out", "usd"]
EVIDENCE_COLS = ["route", "model", "launches", "legacy_launches", "incomplete_outcomes", "unconfirmed_outcomes",
                 "unknown_outcomes", "first_launches", "first_gate_passes", "first_gate_observed",
                 "first_gate_pass_rate", "first_merges", "first_merge_known", "first_merge_rate", "merged_steps"]
TOTAL_COLS = ["launches", "tracked_launches", "legacy_launches", "incomplete_outcomes", "unconfirmed_outcomes",
              "unknown_outcomes", "first_launches", "first_gate_passes", "first_gate_observed",
              "first_gate_pass_rate", "first_merges", "first_merge_known", "first_merge_rate", "merged_steps",
              "launches_per_merged_step", *NOT_LAUNCHED]


def read_ledger(path: pathlib.Path, bad: list[int]) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except ValueError:
            bad[0] += 1
            continue
        if not isinstance(r, dict):
            bad[0] += 1
            continue
        rows.append(r)
    return rows


def by_value(by: str, ledger: pathlib.Path) -> str:
    if by == "plan":
        return ledger.parent.name
    if by == "repo":
        return ledger.parent.parent.name
    return ""


def group_key(r: dict, extra: str) -> tuple:
    model = r.get("model_reported") or r.get("model_requested") or "-"
    return (extra, r.get("route") or r.get("agent") or "unknown", model)


def join_attempts(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Join the lines of one ledger. Return the launches in ledger order and the outcomes without a launch."""
    launches: list[dict] = []
    by_id: dict[str, dict] = {}
    legacy: dict[tuple, list[dict]] = {}  # run lines without an identity, by (step, attempt)
    not_launched: list[dict] = []

    def new(r: dict) -> dict:
        a = {"step": r.get("step"), "run": None, "start": None, "outcome": None, "gate": None}
        launches.append(a)
        if r.get("attempt_id"):
            by_id[r["attempt_id"]] = a
        return a

    for r in rows:
        kind, aid = r.get("kind"), r.get("attempt_id")
        a = by_id.get(aid) if aid else None
        if kind == "start":
            a = a or new(r)
            a["start"] = r
        elif kind == "outcome":
            if a is None and not r.get("launched"):
                not_launched.append(r)
                continue
            a = a or new(r)
            a["outcome"] = r
        elif kind == "gate":
            if not aid:
                for cand in reversed(legacy.get((r.get("step"), r.get("attempt")), [])):
                    route = cand["run"].get("route") or cand["run"].get("agent")
                    if r.get("route") in (None, "", route):
                        a = cand if cand["gate"] is None else None
                        break
            if a is not None:
                a["gate"] = r.get("gate", "none")
                a["gate_ms"] = r.get("gate_ms")
        elif not kind:
            if a is None or a["run"] is not None:
                a = new(r)
            a["run"] = r
            if not aid:
                legacy.setdefault((r.get("step"), r.get("attempt")), []).append(a)
    return launches, not_launched


def gate_of(a: dict) -> str:
    for value in (a["gate"], (a["outcome"] or {}).get("gate"), (a["run"] or {}).get("gate")):
        if value in ("pass", "fail"):
            return value
    return "none"


def gate_ms_of(a: dict) -> int | None:
    """The gate duration in milliseconds: the gate line first, then the outcome line. Old lines have none."""
    for value in (a.get("gate_ms"), (a["outcome"] or {}).get("gate_ms")):
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return value
    return None


def result_of(a: dict) -> str:
    """merged, not-merged, legacy, incomplete or unconfirmed."""
    if a["outcome"] is None:
        return "incomplete" if a["start"] else "legacy"
    d = a["outcome"].get("disposition")
    if d == "merged":
        return "merged"
    return "not-merged" if d in ("failed", "escalated", "limit") else "unconfirmed"


def new_group() -> dict:
    return {"steps": set(), "attempts": 0, "first": 0, "first_pass": 0, "secs": [], "gate_ms": [], "tok_in": 0,
            "tok_out": 0, "usd": 0.0, "usd_reported": 0, **dict.fromkeys(EVIDENCE, 0)}


def rate(part: int, whole: int, digits: int = 3) -> float | None:
    return round(part / whole, digits) if whole else None


def evidence(g: dict) -> dict:
    return {**{k: g[k] for k in EVIDENCE},
            "first_gate_pass_rate": rate(g["first_gate_passes"], g["first_gate_observed"]),
            "first_merge_rate": rate(g["first_merges"], g["first_merge_known"])}


def summarize(ledgers: list[pathlib.Path], by: str) -> tuple[list[dict], list[dict], int]:
    bad = [0]
    groups: dict[tuple, dict] = {}
    totals: dict[str, dict] = {} if by else {"": {**dict.fromkeys(EVIDENCE + NOT_LAUNCHED, 0)}}
    for ledger in ledgers:
        extra = by_value(by, ledger)
        launches, not_launched = join_attempts(read_ledger(ledger, bad))
        total = totals.setdefault(extra, {**dict.fromkeys(EVIDENCE + NOT_LAUNCHED, 0)})
        seen: set = set()
        merged: set = set()
        for a in launches:
            run = a["run"]
            source = run or a["start"] or a["outcome"]
            g = groups.setdefault(group_key(source, extra), new_group())
            gate, result, step = gate_of(a), result_of(a), a["step"]
            if gate_ms_of(a) is not None:
                g["gate_ms"].append(gate_ms_of(a))
            if run is not None:
                g["steps"].add((str(ledger), step))
                g["attempts"] += 1
                if run.get("attempt") == 1 and gate != "none":
                    g["first"] += 1
                    g["first_pass"] += gate == "pass"
                g["secs"].append(run.get("seconds") or 0)
                g["tok_in"] += (run.get("tok_fresh_in") or 0) + (run.get("tok_cache_read") or 0)
                g["tok_out"] += run.get("tok_out") or 0
                cost = run.get("cost_usd")
                if cost is None:
                    cost = run.get("cost_est_usd")
                if cost is not None:
                    g["usd"] += float(cost)
                    g["usd_reported"] += 1
            counts = ["launches", "legacy_launches" if result == "legacy" else "tracked_launches"]
            if result in ("legacy", "incomplete", "unconfirmed"):
                counts.append("unknown_outcomes")
                if result != "legacy":
                    counts.append(result + "_outcomes")
            if step not in seen:
                seen.add(step)
                counts.append("first_launches")
                if gate != "none":
                    counts.append("first_gate_observed")
                    if gate == "pass":
                        counts.append("first_gate_passes")
                if result in ("merged", "not-merged"):
                    counts.append("first_merge_known")
                    if result == "merged":
                        counts.append("first_merges")
            if result == "merged" and step not in merged:
                merged.add(step)
                counts.append("merged_steps")
            for key in counts:
                g[key] += 1
                total[key] += 1
        operator_merged: set = set()
        for r in not_launched:
            disposition, stage = r.get("disposition"), r.get("stage")
            if disposition == "merged":
                operator_merged.add(r.get("step"))
            elif disposition == "wait":
                total["operator_waits"] += 1
            elif disposition == "unavailable":
                total["unavailable_routes"] += 1
            elif stage == "setup":
                total["setup_failures"] += 1
        total["operator_merges"] += len(operator_merged)
    out = []
    for (extra, route, model), g in sorted(groups.items()):
        out.append({
            **({by: extra} if by else {}), "route": route, "model": model, "steps": len(g["steps"]),
            "attempts": g["attempts"], "first_attempts_with_gate": g["first"],
            "first_pass_rate": rate(g["first_pass"], g["first"]),
            "seconds_total": sum(g["secs"]), "seconds_median": statistics.median(g["secs"]) if g["secs"] else 0,
            "gate_runs_timed": len(g["gate_ms"]),
            "gate_seconds_total": round(sum(g["gate_ms"]) / 1000, 1) if g["gate_ms"] else None,
            "gate_seconds_median": round(statistics.median(g["gate_ms"]) / 1000, 1) if g["gate_ms"] else None,
            "tokens_in": g["tok_in"], "tokens_out": g["tok_out"],
            "usd": round(g["usd"], 4) if g["usd_reported"] else None, **evidence(g)})
    sums = [{**({by: extra} if by else {}), **evidence(t),
             "launches_per_merged_step": rate(t["tracked_launches"], t["merged_steps"], 2),
             **{k: t[k] for k in NOT_LAUNCHED}} for extra, t in sorted(totals.items())]
    return out, sums, bad[0]


def retry_stats(ledgers: list[pathlib.Path]) -> tuple[list[dict], list[dict]]:
    """Steps that the driver escalated, by reason, and the launches and merges by attempt number."""
    reasons: dict[str, int] = {}
    numbers: dict[int, list[int]] = {}
    for ledger in ledgers:
        launches, _ = join_attempts(read_ledger(ledger, [0]))
        escalated: dict = {}
        for a in launches:
            source = a["run"] or a["start"] or a["outcome"]
            n = source.get("attempt")
            if isinstance(n, int):
                counts = numbers.setdefault(n, [0, 0])
                counts[0] += 1
                counts[1] += result_of(a) == "merged"
            if a["outcome"] and a["outcome"].get("disposition") == "escalated":
                escalated[a["step"]] = a["outcome"].get("reason") or "unknown"
        for reason in escalated.values():
            reasons[reason] = reasons.get(reason, 0) + 1
    return ([{"reason": k, "steps": v} for k, v in sorted(reasons.items())],
            [{"attempt": k, "launches": v[0], "merges": v[1]} for k, v in sorted(numbers.items())])


def fmt(v, key: str) -> str:
    if v is None:
        return "not reported" if key == "usd" else "n/a"
    if key.endswith("_rate"):
        return f"{v * 100:.0f}%"
    return str(v)


def print_table(cols: list[str], rows: list[dict], form: str) -> None:
    cells = [[fmt(r.get(c), c) for c in cols] for r in rows]
    if form == "tsv":
        for line in [cols, *cells]:
            print("\t".join(line))
        return
    for line in [cols, ["---"] * len(cols), *cells]:
        print("| " + " | ".join(line) + " |")


def main() -> int:
    ap = argparse.ArgumentParser(description="Summarize usage ledgers by route and model.")
    ap.add_argument("--ledger", action="append", default=[], help="a ledger file (repeatable)")
    ap.add_argument("--work", default="", help="directory with ledgers (default $RALPH_WORK, else ~/repo-work)")
    ap.add_argument("--by", choices=("plan", "repo"), default="")
    ap.add_argument("--format", choices=("md", "tsv", "json"), default="md")
    ap.add_argument("--strict", action="store_true", help="a malformed line is an error")
    a = ap.parse_args()
    if a.ledger:
        ledgers = [pathlib.Path(p) for p in a.ledger]
    else:
        root = pathlib.Path(a.work or os.environ.get("RALPH_WORK") or os.path.expanduser("~/repo-work"))
        if not root.is_dir():
            print("report: work directory not found", file=sys.stderr)
            return 2
        ledgers = sorted(root.rglob("ledger.jsonl"))
    try:
        rows, totals, bad = summarize(ledgers, a.by)
        escalated, by_number = retry_stats(ledgers)
    except (OSError, UnicodeDecodeError):
        print("report: cannot read a ledger", file=sys.stderr)
        return 2
    if bad and a.strict:
        print(f"report: {bad} malformed line(s)", file=sys.stderr)
        return 2
    if a.format == "json":
        print(json.dumps({"rows": rows, "totals": totals, "escalated": escalated, "attempts_by_number": by_number,
                          "malformed_lines": bad}, indent=2))
    else:
        lead = [a.by] if a.by else []
        # a launch without a run line (interrupted) is in the attempt evidence only
        print_table(lead + RUN_COLS, [r for r in rows if r["attempts"]], a.format)
        print()
        print_table(lead + EVIDENCE_COLS, rows, a.format)
        print()
        print_table(lead + TOTAL_COLS, totals, a.format)
        print()
        print_table(["escalated_reason", "steps"], [{"escalated_reason": r["reason"], "steps": r["steps"]}
                                                    for r in escalated], a.format)
        print()
        print_table(["attempt", "launches", "merges"], by_number, a.format)
        if bad:
            print(f"\nmalformed lines skipped: {bad}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

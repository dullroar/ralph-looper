#!/usr/bin/env python3
"""Measure what a retry bought, from the usage ledgers and the worker logs. Standard library only.

Usage: retry_stats.py [WORK_ROOT]
    WORK_ROOT is the runtime root of the plan loops. Default: $RALPH_WORK, else `repo-work` in the home
    directory. The tool reads WORK_ROOT/<repo>/<plan>/ledger.jsonl and logs/<step>-<time>.json there.
    It writes nothing. It uses only plans whose ledger has attempt outcome records, and only agent steps.

Terms:
    episode   The attempts of one step in order, until a merge. An attempt number that does not rise
              starts a new episode: somebody reset the counter or removed the worktree ("took over").
    said      The last `STEP-RESULT: <step> done|partial|blocked` line in the worker log of the attempt.
              The tool pairs the logs of a step with its attempts in time order. `none` = no such line.
    commit    The launch record has a `commit` field: the worker made one or more commits.
Tables:
    1. Failed attempts by what the driver could know at that time, and what the next attempt did.
    2. Attempts and merges by attempt number.
    3. The stop rules of the design, applied to the recorded episodes: attempts that the loop would not
       start, their hours, and the merges by a real worker that it would lose.
The output has step and plan names only where a merge would be lost. Do not commit it if a name is private.
"""
from __future__ import annotations

import collections
import glob
import json
import os
import re
import sys


def episodes(root: str) -> list[tuple[list[dict], str]]:
    found: list[tuple[list[dict], str]] = []
    for path in sorted(glob.glob(os.path.join(root, "*", "*", "ledger.jsonl"))):
        work = os.path.dirname(path)
        launches: dict = {}
        outcomes: dict = {}
        order: list[str] = []
        with open(path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                attempt = rec.get("attempt_id")
                if not attempt:
                    continue
                if rec.get("kind") is None:
                    launches[attempt] = rec
                    order.append(attempt)
                elif rec.get("kind") == "outcome":
                    outcomes[attempt] = rec
        if not outcomes:
            continue
        logs = collections.defaultdict(list)
        for name in sorted(glob.glob(os.path.join(work, "logs", "*.json"))):
            match = re.match(r"(.+)-(\d{8}T\d{6})\.json$", os.path.basename(name))
            if match and not match.group(1).startswith("prompt"):
                logs[match.group(1)].append(name)
        used: collections.Counter = collections.Counter()
        steps = collections.defaultdict(list)
        for attempt in order:
            launch, outcome = launches[attempt], outcomes.get(attempt)
            if not outcome or not outcome.get("launched"):
                continue
            if outcome.get("disposition") in ("limit", "wait", "unavailable"):
                continue
            step = launch["step"]
            said = "none"
            files = logs.get(step, [])
            if launch.get("agent") != "script" and used[step] < len(files):
                try:
                    with open(files[used[step]], encoding="utf-8", errors="replace") as handle:
                        hits = re.findall(r"STEP-RESULT:\s*\S+\s+(done|partial|blocked)", handle.read())
                    said = hits[-1] if hits else "none"
                except OSError:
                    said = "none"
            used[step] += 1
            seconds = launch.get("seconds") or 0
            steps[step].append({
                "plan": os.path.basename(work), "step": step, "number": launch.get("attempt") or 0,
                "merged": outcome.get("disposition") == "merged", "seconds": seconds,
                "elapsed": max(outcome.get("elapsed_seconds") or 0, seconds), "commit": bool(launch.get("commit")),
                "script": launch.get("agent") == "script", "said": said, "timeout": bool(outcome.get("worker_timeout")),
            })
        for attempts in steps.values():
            current: list[dict] = []
            for item in attempts:
                if current and item["number"] <= current[-1]["number"]:
                    found.append((current, "taken over"))
                    current = []
                current.append(item)
                if item["merged"]:
                    found.append((current, "merged"))
                    current = []
            if current:
                found.append((current, "open"))
    return [(c, e) for c, e in found if not c[0]["script"]]


def kind(item: dict) -> str:
    if item["timeout"]:
        return "worker timeout"
    if item["said"] == "blocked":
        return "worker said blocked"
    if item["said"] == "partial":
        return "worker said partial"
    if item["seconds"] < 5:
        return "worker ran under 5 seconds"
    return "worker finished, driver gate failed"


def stops(item: dict) -> bool:
    """The stop rules of the design: no new worker after this failed attempt."""
    if item["said"] == "blocked":
        return True
    return (item["timeout"] or item["said"] == "partial") and not item["commit"]


def main(argv: list[str]) -> int:
    root = argv[0] if argv else os.environ.get("RALPH_WORK") or os.path.join(os.path.expanduser("~"), "repo-work")
    found = episodes(root)
    first = sum(1 for c, e in found if e == "merged" and len(c) == 1)
    hours = sum(a["elapsed"] for c, _ in found for a in c) / 3600
    failed = sum(a["elapsed"] for c, _ in found for a in c if not a["merged"]) / 3600
    print(f"agent-step episodes: {len(found)}; merged at the first attempt: {first}; "
          f"hours: {hours:.1f}; hours in failed attempts: {failed:.1f}")

    print("\n1. failed attempts, and the next attempt")
    table: dict = collections.defaultdict(collections.Counter)
    spent: dict = collections.defaultdict(float)
    after: dict = collections.defaultdict(float)
    for attempts, _ in found:
        for i, item in enumerate(attempts):
            if item["merged"]:
                continue
            name = kind(item)
            spent[name] += item["elapsed"] / 3600
            if i + 1 < len(attempts):
                table[name]["next merged" if attempts[i + 1]["merged"] else "next failed"] += 1
                after[name] += attempts[i + 1]["elapsed"] / 3600
            else:
                table[name]["no next attempt"] += 1
    for name in sorted(table):
        row = table[name]
        print(f"   {name:38} n={sum(row.values()):3d} next merged={row['next merged']:3d} next failed={row['next failed']:3d} "
              f"no next attempt={row['no next attempt']:3d} hours={spent[name]:5.1f} hours of the next attempts={after[name]:5.1f}")

    print("\n2. by attempt number")
    by: dict = collections.defaultdict(lambda: [0, 0, 0.0])
    for attempts, _ in found:
        for i, item in enumerate(attempts):
            row = by[min(i + 1, 4)]
            row[0] += 1
            row[1] += item["merged"]
            row[2] += item["elapsed"] / 3600
    for number in sorted(by):
        count, merged, time = by[number]
        print(f"   attempt {number}{'+' if number == 4 else ' '} started={count:4d} merged={merged:4d} hours={time:5.1f}")

    print("\n3. the stop rules, applied to the record")
    skipped = lost = 0
    saved = 0.0
    for attempts, _ in found:
        for i, item in enumerate(attempts):
            if item["merged"] or not stops(item):
                continue
            rest = attempts[i + 1:]
            skipped += len(rest)
            saved += sum(a["elapsed"] for a in rest) / 3600
            for later in rest:
                if later["merged"] and later["seconds"] >= 5:
                    lost += 1
                    print(f"   lost merge: {item['plan']} {item['step']} after '{kind(item)}'")
            break
    print(f"   attempts not started={skipped} hours not spent={saved:.1f} merges by a worker lost={lost}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""Measure worker time and driver verification time from the usage ledgers. Standard library only.

Usage: ledger_stats.py [WORK_ROOT]
    WORK_ROOT is the runtime root of the plan loops. Default: $RALPH_WORK, else `repo-work` in the home
    directory. The tool reads WORK_ROOT/<repo>/<plan>/ledger.jsonl. It writes nothing.

For each plan that has attempt outcome records, it prints one row:
    attempts      Launched attempts that have a launch record and an outcome record.
    worker_min    The sum of the worker seconds (the worker's own gate runs are inside this time).
    verify_min    The sum of (attempt elapsed seconds - worker seconds), for attempts where the driver gate
                  ran. This is the driver gate plus the scope check, the secret guard and the merge. It is
                  an upper limit for the gate time. The ledger has no field for the gate time alone.
    verify_pct    verify_min as a part of worker_min + verify_min.
    gate_fail     Attempts that ended at the driver gate.
    gate_timeout  Attempts where the driver gate reached its timeout.
    median_s, max_s   The median and the maximum of the verification seconds of one attempt.
The output has repository and plan names. Do not commit it if a name is private.
"""
from __future__ import annotations

import glob
import json
import os
import sys


def read(path: str) -> tuple[dict, dict]:
    launches: dict = {}
    outcomes: dict = {}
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
            elif rec.get("kind") == "outcome":
                outcomes[attempt] = rec
    return launches, outcomes


def main(argv: list[str]) -> int:
    root = argv[0] if argv else os.environ.get("RALPH_WORK") or os.path.join(os.path.expanduser("~"), "repo-work")
    head = f"{'repo/plan':58} {'attempts':>8} {'worker_min':>10} {'verify_min':>10} {'verify_pct':>10} " \
           f"{'gate_fail':>9} {'gate_timeout':>12} {'median_s':>8} {'max_s':>6}"
    print(head)
    total = [0, 0.0, 0.0, 0, 0]
    for path in sorted(glob.glob(os.path.join(root, "*", "*", "ledger.jsonl"))):
        launches, outcomes = read(path)
        worker = verify = 0.0
        attempts = fails = timeouts = 0
        spans: list[int] = []
        for attempt, outcome in outcomes.items():
            launch = launches.get(attempt)
            if not launch or not outcome.get("launched"):
                continue
            attempts += 1
            seconds = launch.get("seconds") or 0
            worker += seconds
            if outcome.get("gate") in ("pass", "fail"):
                span = max(0, (outcome.get("elapsed_seconds") or 0) - seconds)
                verify += span
                spans.append(span)
            fails += outcome.get("stage") == "gate"
            timeouts += bool(outcome.get("gate_timeout"))
        if not attempts:
            continue
        spans.sort()
        name = "/".join(path.split(os.sep)[-3:-1])
        print(f"{name[:58]:58} {attempts:8d} {worker / 60:10.1f} {verify / 60:10.1f} "
              f"{100 * verify / max(1.0, worker + verify):10.1f} {fails:9d} {timeouts:12d} "
              f"{spans[len(spans) // 2] if spans else 0:8d} {spans[-1] if spans else 0:6d}")
        for i, value in enumerate((attempts, worker, verify, fails, timeouts)):
            total[i] += value
    print(f"{'TOTAL':58} {total[0]:8d} {total[1] / 60:10.1f} {total[2] / 60:10.1f} "
          f"{100 * total[2] / max(1.0, total[1] + total[2]):10.1f} {total[3]:9d} {total[4]:12d}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

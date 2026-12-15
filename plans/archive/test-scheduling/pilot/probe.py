#!/usr/bin/env python3
"""Run me when: you probe the new schedule of the pilot target with injected faults and two exclusive checks (pilot step Probe).

In scratch clones of the target, with script steps and a fake agent:

  1. Fixture fault: a step breaks the shared fixture (`--fixture-break`) and passes its own focused gate. The new runner must
     not merge it. The owed full level fails before the merge (`escalation check FAILED`, exit 11).
  2. Cross-step fault: a step changes `--cross-file` with `--cross-break` and passes its own gate, but breaks a test that
     the regression level runs. The next regression checkpoint must fail and name the merge of this step (exit 13).
  3. Two drivers run `--check full` at the same time on an exclusive full level. The record shows each lock wait, the
     duration of one check alone and under load, and the number of overlaps (must be 0), from the evidence records.

  probe.py --target REPO --out RECORD --fixture-file F --fixture-break CMD --cross-file F --cross-break CMD
           --regression-cmd CMD [--full-cmd CMD] [--files F ...] [--ids unittest-verbose]
           [--scratch DIR] [--keep]

The commands of the faults must be reversible changes of tracked files. The clones are discarded. The tool reads the target and
writes only in the scratch directory and RECORD. No probe changes test-levels.toml of the target (the level full must be
exclusive already). The exclusive probe reads each check from the evidence record of the driver. The fixture file must match an `escalate` rule of the declaration. Exit codes: 0 all probes passed, 1 a probe failed (the record says where
each fault was caught), 2 bad input. Python standard library only."""
from __future__ import annotations

import argparse
import calendar
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

def fault_plan(args, scratch: Path, name: str, step_cmds, every: int):
    """A clone with the declaration of the target as it is, and a plan of script steps.
    STEP_CMDS: [(run command, touched files)]."""
    base = scratch / name
    base.mkdir(parents=True)
    repo = common.clone(Path(args.target), base / "target")
    steps = []
    for i, (run, files) in enumerate(step_cmds, 1):
        n = f"{i:02d}"
        steps.append((f"{n}-edit", files, f"{run} && echo '{common.MARKER.format(n=n)}' >> {files[0]}"))
    # one `touches` list for each step: write_plan takes one file, so write the plan, then widen the lists
    common.write_plan(repo, [(sid, files[0], run) for sid, files, run in steps],
                      lambda n, f: f"grep -qF '{common.MARKER.format(n=n)}' {f}", every)
    for sid, files, _ in steps:
        step = repo / "plans" / common.PLAN / "steps" / f"{sid}.md"
        step.write_text(step.read_text().replace(f"  - {files[0]}\n", "".join(f"  - {x}\n" for x in dict.fromkeys(files)), 1))
    common.refresh_indexes(repo)
    common.git(repo, "add", "-A")
    if common.git(repo, "diff", "--cached", "--name-only"):
        common.git(repo, "commit", "-q", "-m", "widen touches")
    return repo, base / "work", base / "counter", [s for s, _, _ in steps]


def probe_fixture(args, scratch) -> dict:
    other = (args.files or [args.fixture_file])[0]
    repo, work, counter, ids_ = fault_plan(args, scratch, "fault-fixture",
                                           [("echo ok > /dev/null", [other]), (args.fixture_break, [args.fixture_file]),
                                            ("echo ok > /dev/null", [other])], every=0)
    run, _ = common.run_timed(common.driver_command(Path(args.runner), repo), common.driver_env(work, counter))
    driver_out = work / "target" / common.PLAN / "driver.out"
    text = (run.stdout + run.stderr) + (driver_out.read_text() if driver_out.exists() else "")
    merged = common.plan_status(repo, ids_[1]) == "done"
    caught = run.returncode == 11 and "escalation check FAILED" in text and not merged
    return {"caught": caught, "exit": run.returncode, "merged": merged,
            "where": "escalation-before-merge" if caught else "not caught"}


def probe_cross(args, scratch) -> dict:
    repo, work, counter, ids_ = fault_plan(args, scratch, "fault-cross",
                                           [("echo ok > /dev/null", [args.cross_file]), (args.cross_break, [args.cross_file]),
                                            ("echo ok > /dev/null", [args.cross_file])], every=2)
    run, _ = common.run_timed(common.driver_command(Path(args.runner), repo), common.driver_env(work, counter))
    import re
    found = re.search(r"CHECKPOINT FAILED: regression at ([0-9a-f]{12}); first failing merge: (\S+) ([0-9a-f]{12})", run.stdout)
    named = found[2] if found else ""
    caught = run.returncode == 13 and named == ids_[1]
    return {"caught": caught, "exit": run.returncode, "named": named or "none", "expected": ids_[1],
            "where": "regression-checkpoint" if caught else "not caught"}


PRECISION = 1.0   # seconds: the record time has a precision of one second


def interval(rec: dict) -> tuple[float, float]:
    """The span of one check, from its evidence record. The driver takes `ts` (UTC, whole seconds, cut down) in
    `evidence.write_record`, after the commands and the test IDs ended and the worktree was dropped (`lib/checkpoint.py`).
    So the end is `ts`, and the start is the end minus the sum of `commands[].ms`. The true end lies in [ts, ts + 1).
    The sum leaves out the time between commands, so the start is late and a short clash can stay hidden."""
    end = float(calendar.timegm(time.strptime(rec["ts"], "%Y-%m-%dT%H:%M:%SZ")))
    return end - sum(c["ms"] for c in rec["commands"]) / 1000, end


def overlaps(spans: list[tuple[float, float]]) -> int:
    """Pairs of neighbours that overlap by more than the precision of the record time."""
    spans = sorted(spans)
    return sum(1 for (a1, b1), (a2, b2) in zip(spans, spans[1:]) if a2 < b1 - PRECISION)


def last_check(work: Path, name: str) -> dict | None:
    recs = [r for r in common.evidence_rows(work, name) if r.get("kind") == "manual" and r.get("level") == "full"]
    return recs[-1] if recs else None


def probe_exclusive(args, scratch) -> dict:
    """`--check full` on clones with the declaration of the target as it is (the level must be exclusive): one check alone,
    then two drivers at the same time. The tool reads each check from its evidence record."""
    root = scratch / "excl"
    work = root / "work"
    work.mkdir(parents=True)
    runner = Path(args.runner)
    repos = {}
    for name in ("solo", "alpha", "beta"):
        base = root / name
        base.mkdir()
        repo = common.clone(Path(args.target), base / name)
        if not common.load_declaration(repo)["levels"]["full"].get("exclusive"):
            raise common.ToolError("the exclusive probe needs `exclusive = true` in [levels.full] of test-levels.toml "
                                   "of the target. The tool does not change that key")
        common.write_plan(repo, [("01-edit", args.fixture_file, "true")], lambda n, f: "true", 0)
        repos[name] = repo
    env = common.driver_env(work, root / "counter")
    solo, solo_seconds = common.run_timed(common.driver_command(runner, repos["solo"], check="full"), env)
    outs, seconds = {}, {}

    def go(name):
        outs[name], seconds[name] = common.run_timed(common.driver_command(runner, repos[name], check="full"), env)

    threads = [threading.Thread(target=go, args=(n,)) for n in ("alpha", "beta")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    recs = {n: last_check(work, n) for n in ("alpha", "beta")}
    waits = {n: (r.get("conditions", {}).get("lock_wait_ms", "none") if r else "no record") for n, r in recs.items()}
    spans = [interval(r) for r in recs.values() if r]
    exits = [solo.returncode, outs["alpha"].returncode, outs["beta"].returncode]
    found = overlaps(spans) if len(spans) == 2 else None
    return {"ok": all(e == 0 for e in exits) and found == 0,
            "overlaps": found if found is not None else "unknown (a check left no record)", "waits": waits,
            "alone": round(solo_seconds, 2), "load": {n: round(seconds.get(n, 0), 2) for n in ("alpha", "beta")},
            "exits": exits}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    common.add_target_args(p)
    common.add_fixture_args(p)
    p.add_argument("--fixture-break", required=True, help="a command that breaks the shared fixture")
    p.add_argument("--cross-file", required=True, help="the tracked file that the cross-step fault changes")
    p.add_argument("--cross-break", required=True, help="a command that breaks a test of the regression level")
    args = p.parse_args(argv)
    target, out = Path(args.target).resolve(), Path(args.out)
    try:
        full, regression, _, _ = common.levels_from_target(target, args)
        if not regression:
            raise common.ToolError("the cross-step fault needs a regression command: declare levels.regression in "
                                   "test-levels.toml of the target")
        with common.Scratch(args.scratch, args.keep) as scratch:
            common.check_record_path(out, target, scratch)
            base = common.git(target, "rev-parse", "HEAD")
            fix = probe_fixture(args, scratch)
            cross = probe_cross(args, scratch)
            exc = probe_exclusive(args, scratch)
            lines = ["# Probe record", "", f"base-commit: {base}", f"python-version: {common.python_version()}", "",
                     f"fixture-fault-caught-at: {fix['where']}", f"fixture-fault-exit: {fix['exit']}",
                     f"fixture-fault-merged: {'yes' if fix['merged'] else 'no'}", "",
                     f"cross-fault-caught-at: {cross['where']}", f"cross-fault-exit: {cross['exit']}",
                     f"cross-fault-named-merge: {cross['named']}", f"cross-fault-expected-merge: {cross['expected']}", "",
                     f"exclusive-overlaps: {exc['overlaps']}",
                     f"exclusive-lock-wait-ms: alpha {exc['waits']['alpha']}, beta {exc['waits']['beta']}",
                     f"exclusive-duration-alone-seconds: {exc['alone']}",
                     f"exclusive-duration-under-load-seconds: alpha {exc['load']['alpha']}, beta {exc['load']['beta']}",
                     f"exclusive-exits: {exc['exits']}",
                     f"exclusive-interval-source: evidence records; end = record time (UTC, precision {PRECISION:g} second), "
                     "start = end minus the sum of the command durations"]
            good = fix["caught"] and cross["caught"] and exc["ok"]
            lines.append(f"result: {'pass' if good else 'fail'}")
            common.write_record(out, lines)
            print(f"probe {'pass' if good else 'fail'}; record: {out}")
            return 0 if good else 1
    except (common.ToolError, subprocess.TimeoutExpired) as e:
        print(f"probe: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Run me when: you probe the new schedule of the pilot target with injected faults and two exclusive checks (pilot step Probe).

In scratch clones of the target, with script steps and a fake agent:

  1. Fixture fault: a step breaks the shared fixture (`--fixture-break`) and passes its own focused gate. The new runner must
     not merge it. The owed full level fails before the merge (`escalation check FAILED`, exit 11).
  2. Cross-step fault: a step changes `--cross-file` with `--cross-break` and passes its own gate, but breaks a test that
     the regression level runs. The next regression checkpoint must fail and name the merge of this step (exit 13).
  3. Two drivers run `--check full` at the same time on an exclusive full level. The record shows each lock wait, the
     duration of one check alone and under load, and the number of overlaps (must be 0).

  probe.py --target REPO --out RECORD --fixture-file F --fixture-break CMD --cross-file F --cross-break CMD
           --regression-cmd CMD [--full-cmd CMD] [--files F ...] [--ids unittest-verbose] [--hold SECONDS]
           [--scratch DIR] [--keep]

The commands of the faults must be reversible changes of tracked files. The clones are discarded. The tool reads the target and
writes only in the scratch directory and RECORD. Exit codes: 0 all probes passed, 1 a probe failed (the record says where
each fault was caught), 2 bad input. Python standard library only."""
from __future__ import annotations

import argparse
import subprocess
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

MARK = """import sys, time
with open(sys.argv[1], "a") as f:
    f.write(f"{sys.argv[2]} {sys.argv[3]} {time.time():.3f}\\n")
"""


def fault_plan(args, scratch: Path, name: str, full, regression, ids, step_cmds, every: int):
    """A clone with the declared levels and a plan of script steps. STEP_CMDS: [(run command, touched files)]."""
    base = scratch / name
    base.mkdir(parents=True)
    repo = common.clone(Path(args.target), base / "target")
    count = common.count_script(scratch)
    (repo / "test-levels.toml").write_text(
        common.declaration_text(count, full, regression, args.fixture_file, ids, False, 30))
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


def probe_fixture(args, scratch, full, regression, ids) -> dict:
    other = (args.files or [args.fixture_file])[0]
    repo, work, counter, ids_ = fault_plan(args, scratch, "fault-fixture", full, regression, ids,
                                           [(f"echo ok > /dev/null", [other]), (args.fixture_break, [args.fixture_file]),
                                            ("echo ok > /dev/null", [other])], every=0)
    run, _ = common.run_timed(common.driver_command(Path(args.runner), repo), common.driver_env(work, counter))
    driver_out = work / "target" / common.PLAN / "driver.out"
    text = (run.stdout + run.stderr) + (driver_out.read_text() if driver_out.exists() else "")
    merged = common.plan_status(repo, ids_[1]) == "done"
    caught = run.returncode == 11 and "escalation check FAILED" in text and not merged
    return {"caught": caught, "exit": run.returncode, "merged": merged,
            "where": "escalation-before-merge" if caught else "not caught"}


def probe_cross(args, scratch, full, regression, ids) -> dict:
    repo, work, counter, ids_ = fault_plan(args, scratch, "fault-cross", full, regression, ids,
                                           [("echo ok > /dev/null", [args.cross_file]), (args.cross_break, [args.cross_file]),
                                            ("echo ok > /dev/null", [args.cross_file])], every=2)
    run, _ = common.run_timed(common.driver_command(Path(args.runner), repo), common.driver_env(work, counter))
    import re
    found = re.search(r"CHECKPOINT FAILED: regression at ([0-9a-f]{12}); first failing merge: (\S+) ([0-9a-f]{12})", run.stdout)
    named = found[2] if found else ""
    caught = run.returncode == 13 and named == ids_[1]
    return {"caught": caught, "exit": run.returncode, "named": named or "none", "expected": ids_[1],
            "where": "regression-checkpoint" if caught else "not caught"}


def overlaps(rows: list[tuple[str, float, float]]) -> int:
    spans = sorted((a, b) for _, a, b in rows)
    return sum(1 for (a1, b1), (a2, b2) in zip(spans, spans[1:]) if a2 < b1 - 0.001)


def exclusive_commands(scratch: Path, name: str, log: Path, full, hold: float):
    mark = scratch / "mark.py"
    mark.write_text(MARK)
    return [f"python3 {mark} {log} {name} start", *full, f"sleep {hold}", f"python3 {mark} {log} {name} end"]


def probe_exclusive(args, scratch, full) -> dict:
    root = scratch / "excl"
    work = root / "work"
    work.mkdir(parents=True)
    log = root / "marks.log"
    runner = Path(args.runner)
    names = ["solo", "alpha", "beta"]
    repos = {}
    for name in names:
        base = root / name
        base.mkdir()
        repo = common.clone(Path(args.target), base / name)
        cmds = exclusive_commands(scratch, name, log, full, args.hold)
        text = common.declaration_text(common.count_script(scratch), cmds, None, args.fixture_file, None, True, 30)
        (repo / "test-levels.toml").write_text(text)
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
    marks = {}
    for line in (log.read_text().splitlines() if log.exists() else []):
        name, kind, stamp = line.split()
        marks.setdefault(name, {})[kind] = float(stamp)
    spans = [(n, m["start"], m["end"]) for n, m in marks.items() if n in ("alpha", "beta") and "end" in m]
    waits = {}
    for n in ("alpha", "beta"):
        recs = [r for r in common.evidence_rows(work, n) if r.get("kind") == "manual"]
        waits[n] = recs[-1].get("conditions", {}).get("lock_wait_ms", "none") if recs else "no record"
    ok = (solo.returncode == 0 and all(outs[n].returncode == 0 for n in outs) and len(spans) == 2 and overlaps(spans) == 0)
    return {"ok": ok, "overlaps": overlaps(spans) if len(spans) == 2 else "unknown (a check did not finish)", "waits": waits,
            "alone": round(solo_seconds, 2), "load": {n: round(seconds.get(n, 0), 2) for n in ("alpha", "beta")},
            "exits": [solo.returncode, outs["alpha"].returncode, outs["beta"].returncode]}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    common.add_target_args(p)
    common.add_fixture_args(p)
    p.add_argument("--fixture-break", required=True, help="a command that breaks the shared fixture")
    p.add_argument("--cross-file", required=True, help="the tracked file that the cross-step fault changes")
    p.add_argument("--cross-break", required=True, help="a command that breaks a test of the regression level")
    p.add_argument("--hold", type=float, default=1.0, help="seconds that each exclusive check holds, so that a clash shows")
    args = p.parse_args(argv)
    if not args.regression_cmd and not common.read_declaration(Path(args.target)).get("levels", {}).get("regression"):
        print("probe: the cross-step fault needs a regression command (--regression-cmd)", file=sys.stderr)
        return 2
    target, out = Path(args.target).resolve(), Path(args.out)
    try:
        full, regression, ids, _ = common.levels_from_target(target, args)
        if not regression:
            raise common.ToolError("the cross-step fault needs a regression command (--regression-cmd)")
        with common.Scratch(args.scratch, args.keep) as scratch:
            common.check_record_path(out, target, scratch)
            base = common.git(target, "rev-parse", "HEAD")
            fix = probe_fixture(args, scratch, full, regression, ids)
            cross = probe_cross(args, scratch, full, regression, ids)
            exc = probe_exclusive(args, scratch, full)
            lines = ["# Probe record", "", f"base-commit: {base}", f"python-version: {common.python_version()}", "",
                     f"fixture-fault-caught-at: {fix['where']}", f"fixture-fault-exit: {fix['exit']}",
                     f"fixture-fault-merged: {'yes' if fix['merged'] else 'no'}", "",
                     f"cross-fault-caught-at: {cross['where']}", f"cross-fault-exit: {cross['exit']}",
                     f"cross-fault-named-merge: {cross['named']}", f"cross-fault-expected-merge: {cross['expected']}", "",
                     f"exclusive-overlaps: {exc['overlaps']}",
                     f"exclusive-lock-wait-ms: alpha {exc['waits']['alpha']}, beta {exc['waits']['beta']}",
                     f"exclusive-duration-alone-seconds: {exc['alone']}",
                     f"exclusive-duration-under-load-seconds: alpha {exc['load']['alpha']}, beta {exc['load']['beta']}",
                     f"exclusive-exits: {exc['exits']}", f"exclusive-hold-seconds: {args.hold}"]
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

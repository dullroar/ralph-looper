#!/usr/bin/env python3
"""Run me when: you measure the old and the new test schedule on the pilot target (pilot step Measure).

Runs one fixture plan in scratch clones of the target, with script steps and a fake agent, for two arms and three repeats
each: `full` (the full command in the gate of each step, no declaration) and `new` (focused gates, the declared levels, a
regression checkpoint and acceptance). It records the runs of each level, the wall time of each repeat and the median.
The new arm must also keep the test IDs: the acceptance IDs are compared with the IDs of a full run on the base commit.

The fixture plan has six script steps. Each step appends one marker line to a real tracked file of the target. This is
reversible: the clone is discarded, and `sed -i '/^# pilot-measure/d' FILE` removes the lines. Step 03 changes the shared
fixture (`--fixture-file`). The new schedule owes the full level for that step (an `escalate` rule).

  measure.py --target REPO --out RECORD --fixture-file F [--files F ...] [--full-cmd CMD] [--regression-cmd CMD]
             [--ids unittest-verbose] [--repeats 3] [--regression-every 3] [--scratch DIR] [--keep]

The record says if the new schedule is not faster or does not cut the full runs by 50%. The tool never hides this: it
prints the verdict and still exits 0 when the measurement is complete. Exit codes: 0 measured, 1 a run did not finish
(the record says which), 2 bad input. The target is only read. Python standard library only.
Hosted CI on the exact head is not measured here: the operator step checks it."""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

SUITE_IDS = common.ROOT / "lib" / "suite_ids.py"
ARMS = ("full", "new")


def prepare(arm: str, args, scratch: Path, name: str, full, regression, ids, exclusive, steps):
    """A scratch clone with the fixture plan of an arm. Returns the repo, the work dir and the counter."""
    base = scratch / name
    base.mkdir(parents=True)
    repo = common.clone(Path(args.target), base / "target")
    work, counter = base / "work", base / "counter"
    marker = lambda n, f: f"grep -qF '{common.MARKER.format(n=n)}' {f}"  # noqa: E731
    count = common.count_script(scratch)
    if arm == "full":
        if (repo / "test-levels.toml").exists():
            common.git(repo, "rm", "-q", "-f", "test-levels.toml")
        whole = " && ".join(full)
        gate = lambda n, f: f"{common.count_cmd('full')} && {whole} && {marker(n, f)}"  # noqa: E731
        every = 0
    else:
        text = common.declaration_text(count, full, regression, args.fixture_file, ids, exclusive, 30)
        (repo / "test-levels.toml").write_text(text)
        gate = marker
        every = args.regression_every if regression else 0
    common.write_plan(repo, steps, gate, every)
    return repo, work, counter


def one(arm: str, n: int, args, scratch: Path, full, regression, ids, exclusive, steps) -> dict:
    repo, work, counter = prepare(arm, args, scratch, f"{arm}-{n}", full, regression, ids, exclusive, steps)
    run, seconds = common.run_timed(common.driver_command(Path(args.runner), repo),
                                    common.driver_env(work, counter), timeout=7200)
    counts = common.read_counts(counter)
    states = [common.plan_status(repo, sid) for sid, _, _ in steps]
    row = {"arm": arm, "repeat": n, "exit": run.returncode, "seconds": round(seconds, 2), "full": counts["full"],
           "regression": counts["regression"], "done": states.count("done"), "steps": len(steps), "repo": repo,
           "work": work}
    if run.returncode != 0 or row["done"] != len(steps):
        row["tail"] = " | ".join((run.stdout + run.stderr).strip().splitlines()[-3:])[:300]
    return row


def acceptance_ids_equal(args, scratch: Path, row: dict, full) -> str:
    """Compare the acceptance IDs of a new-arm run with the IDs of a full run on the base commit."""
    acc = [r for r in common.evidence_rows(row["work"], "target") if r.get("kind") == "acceptance"]
    if not acc:
        return "no (no acceptance record)"
    stored = row["work"] / "target" / common.PLAN / "ids" / f"{acc[-1]['tree']}-full.tsv"
    if not stored.is_file():
        return "no (the acceptance run stored no test IDs)"
    (scratch / "ids-base").mkdir()
    base = common.clone(Path(args.target), scratch / "ids-base" / "target")
    run = subprocess.run(["bash", "-c", " && ".join(full)], cwd=base, capture_output=True, text=True,
                         env=dict(common.os.environ, PYTHONDONTWRITEBYTECODE="1"), timeout=7200)
    log, before = scratch / "ids-base.log", scratch / "ids-base.tsv"
    log.write_text(run.stdout + run.stderr, encoding="utf-8")
    got = subprocess.run([sys.executable, "-I", str(SUITE_IDS), "collect", "unittest-verbose", str(log), "--out", str(before)],
                         capture_output=True, text=True)
    if got.returncode != 0:
        return "no (baseline IDs not read: " + (got.stdout + got.stderr).strip().splitlines()[0][:100] + ")"
    cmp_run = subprocess.run([sys.executable, "-I", str(SUITE_IDS), "compare", str(before), str(stored)],
                             capture_output=True, text=True)
    if cmp_run.returncode == 0:
        return "yes"
    return "no (" + (cmp_run.stdout.strip().splitlines() or ["differs"])[-1][:100] + ")"


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    common.add_target_args(p)
    common.add_fixture_args(p)
    p.add_argument("--repeats", type=int, default=3)
    args = p.parse_args(argv)
    target, out = Path(args.target).resolve(), Path(args.out)
    try:
        full, regression, ids, exclusive = common.levels_from_target(target, args)
        steps = common.step_files(args)
        with common.Scratch(args.scratch, args.keep) as scratch:
            common.check_record_path(out, target, scratch)
            base = common.git(target, "rev-parse", "HEAD")
            rows = [one(arm, n, args, scratch, full, regression, ids, exclusive, steps)
                    for arm in ARMS for n in range(1, args.repeats + 1)]
            ids_state = "not checked (needs ids = unittest-verbose)"
            new_ok = [r for r in rows if r["arm"] == "new" and r["exit"] == 0 and r["done"] == r["steps"]]
            if ids == "unittest-verbose" and new_ok:
                ids_state = acceptance_ids_equal(args, scratch, new_ok[0], full)
            lines = ["# Measure record", "", f"base-commit: {base}", f"python-version: {common.python_version()}",
                     f"full-commands: {' && '.join(full)}",
                     f"regression-commands: {' && '.join(regression) if regression else 'none'}",
                     f"steps: {len(steps)} script steps, step 03 changes the shared fixture {args.fixture_file}",
                     f"regression-every: {args.regression_every if regression else 0}", "",
                     "| arm | repeat | exit | steps done | full runs | regression runs | seconds |",
                     "| --- | --- | --- | --- | --- | --- | --- |"]
            lines += [f"| {r['arm']} | {r['repeat']} | {r['exit']} | {r['done']}/{r['steps']} | {r['full']} | "
                      f"{r['regression']} | {r['seconds']} |" for r in rows]
            lines.append("")
            failed = [r for r in rows if r["exit"] != 0 or r["done"] != r["steps"]]
            for r in failed:
                lines.append(f"run-failed: {r['arm']} repeat {r['repeat']}: exit {r['exit']}, "
                             f"{r['done']}/{r['steps']} steps done: {r.get('tail', '')}")
            stat = {}
            for arm in ARMS:
                mine = [r for r in rows if r["arm"] == arm]
                stat[arm] = {"full": common.median([r["full"] for r in mine]), "seconds": common.median([r["seconds"] for r in mine]),
                             "regression": common.median([r["regression"] for r in mine])}
                lines.append(f"median-{arm}: full runs {stat[arm]['full']}, regression runs {stat[arm]['regression']}, "
                             f"seconds {stat[arm]['seconds']}")
            cut = round(100 * (stat["full"]["full"] - stat["new"]["full"]) / stat["full"]["full"], 1) if stat["full"]["full"] else 0.0
            faster = stat["new"]["seconds"] < stat["full"]["seconds"]
            lines += [f"full-run-reduction-percent: {cut}", f"median-faster: {'yes' if faster else 'no'}",
                      f"acceptance-ids-equal: {ids_state}"]
            reasons = []
            if failed:
                reasons.append("a run did not finish")
            if cut < 50:
                reasons.append(f"full runs fell by {cut}%, less than 50%")
            if not faster:
                reasons.append(f"the new schedule is not faster (median {stat['new']['seconds']} s against "
                               f"{stat['full']['seconds']} s)")
            if not ids_state.startswith(("yes", "not checked")):
                reasons.append("the acceptance IDs are not equal to the baseline")
            verdict = "met" if not reasons else "not met: " + "; ".join(reasons)
            lines += [f"criterion-7: {verdict}", "hosted-ci: not measured by this tool"]
            common.write_record(out, lines)
            print(f"measure: criterion 7 {verdict}; record: {out}")
            return 1 if failed else 0
    except (common.ToolError, subprocess.TimeoutExpired) as e:
        print(f"measure: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

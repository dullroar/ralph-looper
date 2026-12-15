#!/usr/bin/env python3
"""Run me when: you measure the old and the new test schedule on the pilot target (pilot step Measure).

Runs one fixture plan in scratch clones of the target, with script steps and a fake agent, for two arms and three repeats
each: `full` (the old runner at --baseline-commit, which ignores test-levels.toml, with the full command in the gate of
each step) and `new` (this runner, focused gates, the declaration of the target as it is, a regression checkpoint and
acceptance). The tool never changes test-levels.toml. The runs of the full arm come from a counter in the gates. The runs
of the new arm come from the evidence records of the driver, by level and kind. The shared fixture must match an
`escalate` rule of the declaration. It records the runs of each level, the wall time of each repeat and the median.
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


def prepare(arm: str, args, scratch: Path, name: str, full, regression, steps):
    """A scratch clone with the fixture plan of an arm. The declaration of the target stays as it is in both arms.
    Returns the repo, the work dir and the counter."""
    base = scratch / name
    base.mkdir(parents=True)
    repo = common.clone(Path(args.target), base / "target")
    work, counter = base / "work", base / "counter"
    marker = lambda n, f: f"grep -qF '{common.MARKER.format(n=n)}' {f}"  # noqa: E731
    if arm == "full":
        # The old runner ignores the declaration: the gate of each step runs the full command, and counts it.
        whole = " && ".join(full)
        gate = lambda n, f: f"{common.count_cmd('full')} && {whole} && {marker(n, f)}"  # noqa: E731
        every = 0
    else:
        gate = marker
        every = args.regression_every if regression else 0
    common.write_plan(repo, steps, gate, every)
    return repo, work, counter


def one(arm: str, n: int, args, scratch: Path, runner: Path, full, regression, steps) -> dict:
    repo, work, counter = prepare(arm, args, scratch, f"{arm}-{n}", full, regression, steps)
    run, seconds = common.run_timed(common.driver_command(runner, repo), common.driver_env(work, counter), timeout=7200)
    if arm == "full":
        counts = common.read_counts(counter)
        by_kind = ""
    else:
        runs = common.level_runs(work, "target")
        counts = {lv: sum(v for (level, _), v in runs.items() if level == lv) for lv in ("full", "regression")}
        by_kind = ", ".join(f"{level} {kind} {v}" for (level, kind), v in sorted(runs.items())) or "none"
    states = [common.plan_status(repo, sid) for sid, _, _ in steps]
    row = {"arm": arm, "repeat": n, "exit": run.returncode, "seconds": round(seconds, 2), "full": counts["full"],
           "regression": counts["regression"], "done": states.count("done"), "steps": len(steps), "repo": repo,
           "work": work, "by_kind": by_kind}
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
    p.add_argument("--baseline-commit", default=common.BASELINE_COMMIT,
                   help="the commit of this checkout whose driver is the old runner of the full arm (default: the "
                        "commit before the plan)")
    args = p.parse_args(argv)
    target, out = Path(args.target).resolve(), Path(args.out)
    try:
        full, regression, ids, _ = common.levels_from_target(target, args)
        steps = common.step_files(args)
        with common.Scratch(args.scratch, args.keep) as scratch:
            common.check_record_path(out, target, scratch)
            runners = {"full": common.baseline_runner(scratch, args.baseline_commit), "new": Path(args.runner)}
            base = common.git(target, "rev-parse", "HEAD")
            rows = [one(arm, n, args, scratch, runners[arm], full, regression, steps)
                    for arm in ARMS for n in range(1, args.repeats + 1)]
            ids_state = "not checked (needs ids = unittest-verbose)"
            new_ok = [r for r in rows if r["arm"] == "new" and r["exit"] == 0 and r["done"] == r["steps"]]
            if ids == "unittest-verbose" and new_ok:
                ids_state = acceptance_ids_equal(args, scratch, new_ok[0], full)
            lines = ["# Measure record", "", f"base-commit: {base}", f"python-version: {common.python_version()}",
                     f"baseline-runner-commit: {args.baseline_commit} (full arm: the old runner, no declaration)",
                     f"full-commands: {' && '.join(full)}",
                     f"regression-commands: {' && '.join(regression) if regression else 'none'}",
                     f"steps: {len(steps)} script steps, step 03 changes the shared fixture {args.fixture_file}",
                     f"regression-every: {args.regression_every if regression else 0}", "",
                     "| arm | repeat | exit | steps done | full runs | regression runs | seconds |",
                     "| --- | --- | --- | --- | --- | --- | --- |"]
            lines += [f"| {r['arm']} | {r['repeat']} | {r['exit']} | {r['done']}/{r['steps']} | {r['full']} | "
                      f"{r['regression']} | {r['seconds']} |" for r in rows]
            lines.append("")
            lines += [f"new-runs-repeat-{r['repeat']}: {r['by_kind']}" for r in rows if r["arm"] == "new"]
            lines.append("")
            failed =[r for r in rows if r["exit"] != 0 or r["done"] != r["steps"]]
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

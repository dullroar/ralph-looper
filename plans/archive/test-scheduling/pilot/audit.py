#!/usr/bin/env python3
"""Run me when: you record the base state and the test IDs of a target before its test levels change (pilot step Audit).

Records the base commit, the Python version, the CI commands, the duration of three full runs and their test IDs.
The tool fails (exit 1) if the three ID lists differ, or if a run fails. It fails with exit 2 if
`lib/suite_ids.py collect` refuses a report because the rows do not match the summary of the suite. Then the record says
`report-split: yes`: the Declare step must write the runner report to its own stream, with the same discovery and exit status.

  audit.py --target REPO --suite-cmd CMD --out RECORD [--ids unittest-verbose|pytest-verbose] [--runs 3] [--scratch DIR] [--keep]

The runs happen in a scratch clone. The tool reads the target and writes only in the scratch directory and RECORD.
It needs no credential and no network. Python standard library only.
Exit codes: 0 audit passed, 1 audit failed (the record says why), 2 bad input or a report that cannot be read."""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

SUITE_IDS = common.ROOT / "lib" / "suite_ids.py"


def ci_commands(repo: Path) -> list[str]:
    """The `run:` commands of the hosted workflows, also the ones in a `run: |` block."""
    found = []
    for wf in sorted((repo / ".github" / "workflows").glob("*.y*ml")):
        lines = wf.read_text(encoding="utf-8").splitlines()
        i = 0
        while i < len(lines):
            m = re.match(r"^(\s*)(?:- )?run:\s*(.*)$", lines[i])
            i += 1
            if not m:
                continue
            indent, rest = len(m[1]), m[2].strip()
            if rest in ("|", "|-", ">", ">-"):
                while i < len(lines) and (not lines[i].strip() or len(lines[i]) - len(lines[i].lstrip()) > indent):
                    if lines[i].strip():
                        found.append(f"{wf.name}: {lines[i].strip()}")
                    i += 1
            elif rest:
                found.append(f"{wf.name}: {rest}")
    return found


def one_run(clone: Path, cmd: str, ids_format: str, scratch: Path, n: int) -> dict:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    start = time.monotonic()
    run = subprocess.run(["bash", "-c", cmd], cwd=clone, capture_output=True, text=True, env=env, timeout=7200)
    seconds = time.monotonic() - start
    log = scratch / f"run{n}.log"
    log.write_text(run.stdout + run.stderr, encoding="utf-8")
    row = {"seconds": round(seconds, 1), "exit": run.returncode, "ids": None, "hash": "", "error": ""}
    out = scratch / f"run{n}.tsv"
    done = subprocess.run([sys.executable, "-I", str(SUITE_IDS), "collect", ids_format, str(log), "--out", str(out)],
                          capture_output=True, text=True)
    if done.returncode != 0:
        row["error"] = (done.stdout + done.stderr).strip().splitlines()[0] if (done.stdout + done.stderr).strip() else "collect failed"
        row["collect_exit"] = done.returncode
        return row
    data = out.read_bytes()
    row["ids"] = len(data.splitlines())
    row["hash"] = hashlib.sha256(data).hexdigest()[:16]
    row["file"] = out
    return row


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    common.add_target_args(p)
    p.add_argument("--suite-cmd", required=True, help="the command of the full suite; it prints the report")
    p.add_argument("--ids", default="unittest-verbose", choices=["unittest-verbose", "pytest-verbose"],
                   help="the ID format (a verbose unittest or pytest log; other formats need a report file)")
    p.add_argument("--runs", type=int, default=3)
    args = p.parse_args(argv)
    target = Path(args.target).resolve()
    out = Path(args.out)
    try:
        with common.Scratch(args.scratch, args.keep) as scratch:
            common.check_record_path(out, target, scratch)
            clone = common.clone(target, scratch / "clone")
            base = common.git(clone, "rev-parse", "HEAD")
            rows = [one_run(clone, args.suite_cmd, args.ids, scratch, n) for n in range(1, args.runs + 1)]
            lines = ["# Audit record", "", f"base-commit: {base}", f"python-version: {common.python_version()}",
                     f"suite-command: {args.suite_cmd}", f"id-format: {args.ids}", f"runs: {args.runs}"]
            lines += [f"ci-command: {c}" for c in ci_commands(clone)] or ["ci-command: none (no hosted workflow found)"]
            problems = []
            for n, r in enumerate(rows, 1):
                lines += [f"run-{n}-seconds: {r['seconds']}", f"run-{n}-exit: {r['exit']}",
                          f"run-{n}-ids: {r['ids'] if r['ids'] is not None else 'none'}",
                          f"run-{n}-id-hash: {r['hash'] or 'none'}"]
                if r["exit"] != 0:
                    problems.append(f"run {n} exit {r['exit']}")
            refused = [r for r in rows if r["ids"] is None]
            split = any("inventory does not match the suite summary" in r["error"] for r in refused)
            lines.append(f"report-split: {'yes' if split else 'no'}")
            if split:
                lines.append("report-split-action: the Declare step writes the runner report to its own stream, "
                             "with the same discovery and exit status")
            for r in refused:
                lines.append(f"collect-refused: {r['error']}")
            durations = [r["seconds"] for r in rows]
            lines.append(f"median-seconds: {common.median(durations)}")
            if refused:
                lines += ["ids-equal: unknown", "result: fail (ids not read)"]
                common.write_record(out, lines)
                print("\n".join(lines[-3:]))
                return 2
            equal = len({r["hash"] for r in rows}) == 1
            lines.append(f"ids-equal: {'yes' if equal else 'no'}")
            if not equal:
                sets = [set(r["file"].read_text().splitlines()) for r in rows]
                diff = sorted(set.union(*sets) - set.intersection(*sets))
                lines += [f"id-differs: {x}" for x in diff[:20]]
                problems.append("the ID lists differ")
            result = "pass" if not problems else "fail (" + "; ".join(problems) + ")"
            lines.append(f"result: {result}")
            common.write_record(out, lines)
            print(f"audit {result}; record: {out}")
            return 0 if not problems else 1
    except (common.ToolError, subprocess.TimeoutExpired) as e:
        print(f"audit: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

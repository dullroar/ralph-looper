"""Run me when: you change a tool of the pilot (audit.py, measure.py or probe.py). Shared helpers.

Python standard library only. No helper writes outside the scratch directory and the record file.
No helper needs a credential or the network."""
from __future__ import annotations

import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]   # the ralph-looper checkout that holds these tools
IDENT = dict(GIT_AUTHOR_NAME="pilot", GIT_AUTHOR_EMAIL="pilot@example.com", GIT_COMMITTER_NAME="pilot",
             GIT_COMMITTER_EMAIL="pilot@example.com")
PLAN = "pilot"
MARKER = "# pilot-measure {n}"
CLEAN_ENV_PREFIXES = ("AGENT_CMD", "FAKE_", "PILOT_")


class ToolError(Exception):
    """A bad argument or a failed setup. The tool prints the message and exits 2."""


def git(cwd, *args, check=True) -> str:
    run = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=dict(os.environ, **IDENT))
    if check and run.returncode != 0:
        raise ToolError(f"git {' '.join(args)}: {run.stderr.strip()}")
    return run.stdout.strip()


class Scratch:
    """A new directory for all files of a tool run. It is removed at the end unless `keep` is set."""

    def __init__(self, path: str | None, keep: bool):
        self.keep = keep or bool(path)
        if path:
            self.path = Path(path).resolve()
            if self.path.exists() and any(self.path.iterdir()):
                raise ToolError(f"scratch directory is not empty: {self.path}")
            self.path.mkdir(parents=True, exist_ok=True)
        else:
            self.path = Path(tempfile.mkdtemp(prefix="pilot-")).resolve()

    def __enter__(self) -> Path:
        return self.path

    def __exit__(self, *exc) -> None:
        if not self.keep:
            shutil.rmtree(self.path, ignore_errors=True)


def check_record_path(record: Path, target: Path, scratch: Path) -> None:
    """The record file may be a new file, also in the work tree of the target (a child plan keeps its records there).
    It must not be inside `.git`, inside the scratch directory, or an existing file of the target."""
    record, target = record.resolve(), target.resolve()
    if scratch == record or scratch in record.parents:
        raise ToolError(f"the record file must be outside the scratch directory {scratch}")
    if target in record.parents:
        if ".git" in record.relative_to(target).parts:
            raise ToolError("the record file must be outside .git")
        if record.exists() and git(target, "ls-files", "--", str(record.relative_to(target))):
            raise ToolError(f"the record file is a tracked file of the target: {record}")


def clone(target: Path, dest: Path) -> Path:
    """A scratch clone of the target at its current commit. The target is only read."""
    if not (target / ".git").exists():
        raise ToolError(f"not a Git repository: {target}")
    git(dest.parent, "clone", "-q", "--no-hardlinks", str(target.resolve()), str(dest))
    return dest


def median(values) -> float:
    return round(statistics.median(values), 2) if values else 0.0


def write_record(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def read_declaration(target: Path) -> dict:
    f = target / "test-levels.toml"
    return tomllib.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}


def python_version() -> str:
    return sys.version.split()[0]


def count_script(scratch: Path) -> Path:
    """The counter. Each level of the schedule starts with `bash count.sh LABEL`: one line for each run of a level."""
    f = scratch / "count.sh"
    f.write_text('#!/usr/bin/env bash\necho "$1" >> "$PILOT_COUNT"\n')
    return f


def count_cmd(label: str) -> str:
    """The counter as a command with no path, so that no scratch path goes into a tracked file of the clone.
    The driver passes PILOT_COUNT to gates and level commands (see driver_env)."""
    return f'echo {label} >> "$PILOT_COUNT"'


def refresh_indexes(repo: Path) -> None:
    """Regenerate the generated indexes of the clone, if the target has them, so that its context check passes."""
    if (repo / "scripts" / "build_indexes.py").is_file():
        subprocess.run([sys.executable, "scripts/build_indexes.py"], cwd=repo, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)


def toml_list(commands) -> str:
    return "[" + ", ".join(json.dumps(c) for c in commands) + "]"


def declaration_text(counter: Path, full: list[str], regression: list[str] | None, fixture: str, ids: str | None,
                     exclusive: bool, timeout: int) -> str:
    """A declaration for the scratch plan. Each level counts its runs, then runs the commands of the target."""
    del counter  # kept for the callers; the count is a command with no path (count_cmd)
    out = ["schema_version = 1", ""]
    if regression:
        out += ["[levels.regression]", f"commands = {toml_list([count_cmd('regression'), *regression])}",
                f"timeout_minutes = {timeout}", ""]
    out += ["[levels.full]", f"commands = {toml_list([count_cmd('full'), *full])}", f"timeout_minutes = {timeout}",
            f"exclusive = {'true' if exclusive else 'false'}"]
    if ids:
        out.append(f"ids = {json.dumps(ids)}")
    out += ["", "[[escalate]]", 'reason = "the shared fixture serves many tests"', f"paths = [{json.dumps(fixture)}]",
            'level = "full"', f"compare_ids = {'true' if ids else 'false'}", ""]
    return "\n".join(out)


def levels_from_target(target: Path, args) -> tuple[list[str], list[str] | None, str | None, bool]:
    """Full and regression commands: from the arguments, else from the declaration of the target."""
    decl = read_declaration(target).get("levels", {})
    full = [args.full_cmd] if args.full_cmd else list(decl.get("full", {}).get("commands", []))
    reg = [args.regression_cmd] if args.regression_cmd else (list(decl.get("regression", {}).get("commands", [])) or None)
    ids = args.ids or decl.get("full", {}).get("ids")
    if not full:
        raise ToolError("no full command: pass --full-cmd or declare levels.full in test-levels.toml of the target")
    return full, reg, ids, bool(decl.get("full", {}).get("exclusive", False))


def step_files(args) -> list[tuple[str, str, str]]:
    """The six script steps: (id, file, run command). Step 3 changes the shared fixture."""
    files = [f for f in args.files] or [args.fixture_file]
    rows = []
    for i in range(1, 7):
        n = f"{i:02d}"
        sid = f"{n}-edit"
        if i == 3:
            target_file = args.fixture_file
            run = args.fixture_run or f"echo '{MARKER.format(n=n)}' >> {target_file}"
        else:
            target_file = files[(i - 1) % len(files)]
            run = f"echo '{MARKER.format(n=n)}' >> {target_file}"
        rows.append((sid, target_file, run))
    return rows


def write_plan(repo: Path, steps, gate_for, every: int, plan: str = PLAN) -> None:
    """Write the plan files of the fixture plan in the scratch clone and commit them."""
    folder = repo / "plans" / plan
    (folder / "steps").mkdir(parents=True, exist_ok=True)
    (folder / "goal.md").write_text("# goal\n")
    (folder / "plan.md").write_text('---\ngist: "Read me when: pilot fixture plan"\n---\n# plan\n')
    loop = "max_attempts: 1\ngate_shell: bash\n" + (f"regression_every: {every}\n" if every else "")
    (folder / "loop.yaml").write_text(loop)
    previous = ""
    for sid, file, run in steps:
        n = sid.split("-")[0]
        (folder / "steps" / f"{sid}.md").write_text(
            f"---\nid: {sid}\nstatus: pending\ndepends_on: [{previous}]\ntouches:\n  - {file}\nlane: none\n"
            f"agent: script\nrun: {run}\ngate: {gate_for(n, file)}\n---\n# {sid}\n")
        previous = sid
    refresh_indexes(repo)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "pilot fixture plan")


def driver_env(work: Path, counter: Path | None = None) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith(CLEAN_ENV_PREFIXES) and k != "LOCAL_AGENT_CMD"}
    env.update(IDENT, RALPH_WORK=str(work), AGENT_CMD=f"bash {ROOT / 'tests' / 'fake-agent.sh'}", RALPH_AGENT="claude",
               SLEEP_SECS="0", PYTHONDONTWRITEBYTECODE="1")
    if counter:
        env["PILOT_COUNT"] = str(counter)
    return env


def driver_command(runner: Path, repo: Path, plan: str = PLAN, check: str | None = None) -> list[str]:
    c = [str(runner / "ralph-looper"), "--repo", str(repo), "--plan", plan, "--agent", "claude"]
    if check:
        c += ["--check", check]
    return c


def run_timed(cmd, env, timeout=1800):
    start = time.monotonic()
    run = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=timeout)
    return run, time.monotonic() - start


def plan_status(repo: Path, sid: str, plan: str = PLAN) -> str:
    text = git(repo, "show", f"plan/{plan}:plans/{plan}/steps/{sid}.md", check=False)
    found = re.search(r"^status: (\w+)$", text, re.M)
    return found[1] if found else "missing"


def read_counts(counter: Path) -> dict:
    lines = counter.read_text().split() if counter.exists() else []
    return {k: lines.count(k) for k in ("full", "regression")}


def evidence_rows(work: Path, repo_name: str, plan: str = PLAN) -> list[dict]:
    f = work / repo_name / plan / "evidence.jsonl"
    return [json.loads(x) for x in f.read_text().splitlines() if x.strip()] if f.exists() else []


def add_target_args(p) -> None:
    p.add_argument("--target", required=True, help="the Git repository to measure (read only)")
    p.add_argument("--out", required=True, help="the record file (outside the target)")
    p.add_argument("--scratch", help="a new empty directory for scratch files (default: a temporary directory)")
    p.add_argument("--keep", action="store_true", help="keep the scratch directory")
    p.add_argument("--runner", default=str(ROOT), help="the ralph-looper checkout with the driver (default: this one)")


def add_fixture_args(p) -> None:
    p.add_argument("--full-cmd", help="the full command (default: levels.full.commands of the target)")
    p.add_argument("--regression-cmd", help="the regression command (default: levels.regression of the target)")
    p.add_argument("--ids", help="the ID format of the full level, for example unittest-verbose")
    p.add_argument("--files", nargs="*", default=[], help="tracked files that the script steps may change")
    p.add_argument("--fixture-file", required=True, help="the tracked shared fixture that step 03 changes")
    p.add_argument("--fixture-run", help="a reversible command for step 03 (default: append a marker line)")
    p.add_argument("--regression-every", type=int, default=3)

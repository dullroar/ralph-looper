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
sys.path.insert(0, str(ROOT / "lib"))
import levels  # noqa: E402  (the reader of the declaration, so that the tools and the runner read it in the same way)

BASELINE_COMMIT = "2791d4af56684bdeb22976959b17341b9b688ea6"   # the runner before this plan: criterion 1 baseline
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


def python_version() -> str:
    return sys.version.split()[0]


def count_cmd(label: str) -> str:
    """The counter as a command with no path, so that no scratch path goes into a tracked file of the clone.
    The driver passes PILOT_COUNT to the gates (see driver_env). Only the full arm (the old runner) counts this way."""
    return f'echo {label} >> "$PILOT_COUNT"'


def baseline_runner(scratch: Path, commit: str) -> Path:
    """A scratch clone of the runner (this checkout) at COMMIT: the old runner, which ignores test-levels.toml."""
    if git(ROOT, "cat-file", "-t", f"{commit}^{{commit}}", check=False) != "commit":
        raise ToolError(f"the baseline commit does not exist in {ROOT.name}: {commit}")
    dest = scratch / "baseline-runner"
    git(scratch, "clone", "-q", "--no-hardlinks", "--no-checkout", str(ROOT), str(dest))
    git(dest, "checkout", "-q", "--detach", commit)
    if not (dest / "ralph-looper").is_file():
        raise ToolError(f"the baseline commit has no driver: {commit}")
    return dest


def refresh_indexes(repo: Path) -> None:
    """Regenerate the generated indexes of the clone, if the target has them, so that its context check passes."""
    if (repo / "scripts" / "build_indexes.py").is_file():
        subprocess.run([sys.executable, "scripts/build_indexes.py"], cwd=repo, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)


def toml_list(commands) -> str:
    return "[" + ", ".join(json.dumps(c) for c in commands) + "]"


def set_level_commands(text: str, level: str, commands: list[str]) -> str:
    """The declaration TEXT with the commands of one level replaced. Every other key stays as it is.
    The result is parsed and compared with the original: only that list may differ."""
    lines = text.splitlines(keepends=True)
    start = next((i for i, x in enumerate(lines) if x.strip() == f"[levels.{level}]"), None)
    if start is None:
        raise ToolError(f"the declaration has no [levels.{level}] table")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].lstrip().startswith("[")), len(lines))
    key = next((i for i in range(start + 1, end) if re.match(r"\s*commands\s*=\s*\[", lines[i])), None)
    if key is None:
        raise ToolError(f"cannot find `commands = [...]` in [levels.{level}] of the declaration")
    begin = sum(len(x) for x in lines[:key]) + lines[key].index("[")
    depth, quote, i = 0, "", begin
    while i < len(text):
        c = text[i]
        if quote:
            if c == "\\" and quote == '"':
                i += 1
            elif c == quote:
                quote = ""
        elif c in "\"'":
            quote = c
        elif c == "[":
            depth += 1
        elif c == "]":
            depth -= 1
            if depth == 0:
                break
        i += 1
    else:
        raise ToolError(f"the commands of [levels.{level}] are not closed")
    new = text[:begin] + toml_list(commands) + text[i + 1:]
    want = tomllib.loads(text)
    want["levels"][level]["commands"] = list(commands)
    if tomllib.loads(new) != want:
        raise ToolError(f"cannot change the commands of [levels.{level}] without other changes")
    return new


def load_declaration(target: Path) -> dict:
    """The checked declaration of the target. The tools never write it in the target."""
    f = target / "test-levels.toml"
    if not f.is_file():
        raise ToolError(f"the target has no test-levels.toml: {target}")
    try:
        return levels.load(f)
    except (levels.Invalid, tomllib.TOMLDecodeError, OSError) as e:
        raise ToolError(f"test-levels.toml of the target is not valid: {e}")


def check_fixture_rule(decl: dict, fixture: str) -> None:
    """The shared fixture must owe a broader level: it must match an `escalate` rule of the declaration."""
    rules = decl.get("escalate", [])
    if not any(levels.matches(fixture, r["paths"]) for r in rules):
        shown = "; ".join(f"{r['level']} for {', '.join(r['paths'])}" for r in rules) or "none"
        raise ToolError(f"the fixture file {fixture} matches no escalate rule of test-levels.toml (rules: {shown})")


def levels_from_target(target: Path, args) -> tuple[list[str], list[str] | None, str | None, bool]:
    """Full and regression commands, the IDs form and the exclusive flag: from the declaration of the target as it is.
    A command argument must equal the declared one: a tool does not change the declaration."""
    if not (target / "test-levels.toml").is_file() and not args.full_cmd:
        raise ToolError("no full command: pass --full-cmd or declare levels.full in test-levels.toml of the target")
    decl = load_declaration(target)
    lv = decl["levels"]
    full = list(lv["full"]["commands"])
    reg = list(lv.get("regression", {}).get("commands", [])) or None
    ids = lv["full"].get("ids")
    for flag, given, declared in (("--full-cmd", args.full_cmd, full), ("--regression-cmd", args.regression_cmd, reg),
                                  ("--ids", args.ids, [ids] if ids else None)):
        if given and declared != [given]:
            raise ToolError(f"{flag} differs from test-levels.toml of the target. The tools use the declaration as it is: "
                            "change the declaration of the target, or leave the argument out")
    check_fixture_rule(decl, args.fixture_file)
    return full, reg, ids, bool(lv["full"].get("exclusive", False))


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


def driver_env(work: Path, counter: Path | None = None, **extra: str) -> dict:
    """The environment of a driver. Scratch paths go here, never into a tracked file. EXTRA names start with PILOT_."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(CLEAN_ENV_PREFIXES) and k != "LOCAL_AGENT_CMD"}
    env.update(IDENT, RALPH_WORK=str(work), AGENT_CMD=f"bash {ROOT / 'tests' / 'fake-agent.sh'}", RALPH_AGENT="claude",
               SLEEP_SECS="0", PYTHONDONTWRITEBYTECODE="1")
    if counter:
        env["PILOT_COUNT"] = str(counter)
    env.update(extra)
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
    """The runs of the full arm (the old runner): the gates count with count_cmd."""
    lines = counter.read_text().split() if counter.exists() else []
    return {k: lines.count(k) for k in ("full", "regression")}


def evidence_rows(work: Path, repo_name: str, plan: str = PLAN) -> list[dict]:
    f = work / repo_name / plan / "evidence.jsonl"
    return [json.loads(x) for x in f.read_text().splitlines() if x.strip()] if f.exists() else []


RUN_KINDS = ("escalation", "checkpoint", "acceptance")


def level_runs(work: Path, repo_name: str, plan: str = PLAN) -> dict[tuple[str, str], int]:
    """The runs of the new runner, from its evidence records: {(level, kind): runs}. A manual check is not a run of the plan."""
    runs: dict[tuple[str, str], int] = {}
    for rec in evidence_rows(work, repo_name, plan):
        if rec.get("kind") in RUN_KINDS and rec.get("level") in ("regression", "full"):
            key = (rec["level"], rec["kind"])
            runs[key] = runs.get(key, 0) + 1
    return runs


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

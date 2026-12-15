#!/usr/bin/env python3
"""Read and check the test-level declaration (test-levels.toml) and decide the owed level.

Run me when: you must check a declaration, or learn which test level a change owes.

Usage:
  levels.py validate FILE
  levels.py owed FILE [--test-level regression|full] PATH...
  levels.py digest FILE
  levels.py show FILE LEVEL
  levels.py exclusive-gates REPO COMMIT PLAN

exclusive-gates is the check of the drivers before a dispatch with more than one job (design: "Concurrency and
timed tests"). It reads test-levels.toml and the step files of PLAN at COMMIT. A step that is not done and has a gate
with a command of a level that has `exclusive = true` is refused: the tool prints the step, the command and the
correction, and exits 1. This module also has HostLock, the lock for exclusive checks (exclusive.lock in the runtime root).

Exit codes: 0 = ok, 1 = invalid declaration or refused gate, 2 = file cannot be read or bad usage.
Needs Python 3.11 or later (tomllib). Uses the path rules of pick_step.py.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
import tomllib
from pathlib import Path

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None
    import msvcrt

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pick_step  # noqa: E402

DECLARATION = "test-levels.toml"
SCHEMA_VERSION = 1
LEVELS = ("focused", "regression", "full")
DECLARED = ("regression", "full")
RANK = {name: i for i, name in enumerate(LEVELS)}
TOP_KEYS = {"schema_version", "levels", "escalate", "contract"}
LEVEL_KEYS = {"commands", "timeout_minutes", "exclusive", "ids", "ci_workflow", "ci_only"}
ESCALATE_KEYS = {"reason", "paths", "level", "compare_ids"}
CONTRACT_KEYS = {"name", "paths", "check", "consumers"}
IDS_FORM = re.compile(r"^(unittest-verbose|pytest-verbose|junit:\S.*|lines:\S.*)$")


class Invalid(Exception):
    pass


def is_str_list(v, allow_empty=False) -> bool:
    return isinstance(v, list) and (allow_empty or bool(v)) and all(isinstance(x, str) and x for x in v)


def is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def unknown(where: str, table: dict, allowed: set[str], errors: list[str]) -> None:
    for key in sorted(set(table) - allowed):
        errors.append(f"{where}: unknown key '{key}'")


def check_level(name: str, lv, errors: list[str]) -> None:
    where = f"levels.{name}"
    if not isinstance(lv, dict):
        errors.append(f"{where}: must be a table")
        return
    unknown(where, lv, LEVEL_KEYS, errors)
    if not is_str_list(lv.get("commands")):
        errors.append(f"{where}.commands: needs a non-empty list of strings")
    if "timeout_minutes" in lv and not (is_int(lv["timeout_minutes"]) and lv["timeout_minutes"] > 0):
        errors.append(f"{where}.timeout_minutes: must be a positive integer")
    if "exclusive" in lv and not isinstance(lv["exclusive"], bool):
        errors.append(f"{where}.exclusive: must be true or false")
    if "ids" in lv and not (isinstance(lv["ids"], str) and IDS_FORM.match(lv["ids"])):
        errors.append(f"{where}.ids: must be unittest-verbose, pytest-verbose, junit:<glob> or lines:<file>")
    if "ci_workflow" in lv and not (isinstance(lv["ci_workflow"], str) and lv["ci_workflow"]):
        errors.append(f"{where}.ci_workflow: must be a non-empty string")
    if "ci_only" in lv and not is_str_list(lv["ci_only"], allow_empty=True):
        errors.append(f"{where}.ci_only: must be a list of strings")


def check_rule(where: str, rule, allowed: set[str], required: tuple[str, ...], errors: list[str]) -> None:
    if not isinstance(rule, dict):
        errors.append(f"{where}: must be a table")
        return
    unknown(where, rule, allowed, errors)
    for key in required:
        if key not in rule:
            errors.append(f"{where}.{key}: missing")
    for key in ("reason", "name", "check"):
        if key in rule and not (isinstance(rule[key], str) and rule[key]):
            errors.append(f"{where}.{key}: must be a non-empty string")
    for key in ("paths", "consumers"):
        if key in rule and not is_str_list(rule[key]):
            errors.append(f"{where}.{key}: needs a non-empty list of strings")
    if "level" in rule and rule["level"] not in DECLARED:
        errors.append(f"{where}.level: must be one of {', '.join(DECLARED)}")
    if "compare_ids" in rule and not isinstance(rule["compare_ids"], bool):
        errors.append(f"{where}.compare_ids: must be true or false")


def problems(data: dict) -> list[str]:
    errors: list[str] = []
    unknown("top level", data, TOP_KEYS, errors)
    if data.get("schema_version") != SCHEMA_VERSION or not is_int(data.get("schema_version")):
        errors.append(f"schema_version: must be {SCHEMA_VERSION}")
    levels = data.get("levels")
    if not isinstance(levels, dict):
        errors.append("levels: missing or not a table")
        levels = {}
    for name in sorted(set(levels) - set(DECLARED)):
        errors.append(f"levels.{name}: unknown level")
    if "full" not in levels:
        errors.append("levels.full: required")
    for name in DECLARED:
        if name in levels:
            check_level(name, levels[name], errors)
    for key, allowed, required in (("escalate", ESCALATE_KEYS, ("reason", "paths", "level")),
                                   ("contract", CONTRACT_KEYS, ("name", "paths", "check", "consumers"))):
        rules = data.get(key, [])
        if not isinstance(rules, list):
            errors.append(f"{key}: must be an array of tables")
            continue
        for i, rule in enumerate(rules):
            check_rule(f"{key}[{i}]", rule, set(allowed), required, errors)
    return errors


def load(file: Path) -> dict:
    """Return the checked declaration. Raise OSError, tomllib.TOMLDecodeError or Invalid."""
    data = tomllib.loads(file.read_text(encoding="utf-8"))
    errors = problems(data)
    if errors:
        raise Invalid("\n".join(errors))
    return data


def matches(path: str, globs: list[str]) -> bool:
    return any(pick_step.overlaps(path, g) for g in globs)


def owed(data: dict, file: Path, paths: list[str], test_level: str | None) -> dict:
    """Pick the highest level that the changed PATHS ask for. The first rule wins a tie."""
    best = {"level": "focused", "rule": "none", "compare_ids": False}

    def offer(level: str, rule: str, compare: bool) -> None:
        if RANK[level] > RANK[best["level"]]:
            best.update(level=level, rule=rule, compare_ids=compare)
        elif level == best["level"] and rule == best["rule"]:
            best["compare_ids"] = best["compare_ids"] or compare

    if test_level:
        offer(test_level, "test_level", False)
    for path in paths:
        if path in (DECLARATION, file.name):
            offer("full", "declaration-changed", False)
    for rule in data.get("escalate", []):
        if any(matches(p, rule["paths"]) for p in paths):
            offer(rule["level"], rule["reason"], bool(rule.get("compare_ids", False)))
    return best


def commands_digest(level: dict) -> str:
    text = json.dumps(level["commands"], separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


LOCK_NAME = "exclusive.lock"
SEPARATOR = r"(?:&&|\|\||;|\|)"


def runtime_root(work) -> Path:
    """The runtime root (RALPH_WORK) of a work directory <root>/<repo>/<plan>."""
    return Path(work).resolve().parent.parent


class HostLock:
    """The lock for exclusive checks: one holder for the host. The operating system frees it when the holder ends,
    also after kill -9. Child processes do not inherit it (the descriptor is not inheritable). Use as a context
    manager. `wait_ms` is the time that the wait took."""

    def __init__(self, root, poll: float = 0.2):
        self.path = Path(root) / LOCK_NAME
        self.poll = poll
        self.fd = None
        self.wait_ms = 0

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o644)
        start = time.monotonic()
        while True:
            try:
                if fcntl:
                    fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                else:
                    msvcrt.locking(self.fd, msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                time.sleep(self.poll)
        self.wait_ms = int((time.monotonic() - start) * 1000)
        return self

    def __exit__(self, *exc):
        if self.fd is not None:
            os.close(self.fd)   # closing releases the lock
            self.fd = None


def normal(text: str) -> str:
    return " ".join(text.split())


def exclusive_commands(data: dict) -> list[tuple[str, str]]:
    """(command, level) for each command of a level with exclusive = true."""
    return [(normal(c), name) for name in DECLARED if data["levels"].get(name, {}).get("exclusive")
            for c in data["levels"][name]["commands"]]


def gate_clashes(data: dict, gates: dict[str, str]) -> list[tuple[str, str, str]]:
    """(step, command, level) for each gate in GATES that runs a command of an exclusive level.

    A command matches when it is a whole command of the gate: between the start, the end or one of && || ; |."""
    found = []
    for sid, gate in sorted(gates.items()):
        text = normal(gate)
        for command, name in exclusive_commands(data):
            if re.search(rf"(?:^|{SEPARATOR})\s*{re.escape(command)}\s*(?:$|{SEPARATOR})", text):
                found.append((sid, command, name))
    return found


def git_text(repo: str, *args: str):
    run = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, encoding="utf-8")
    return run.stdout if run.returncode == 0 else None


def cmd_exclusive_gates(repo: str, commit: str, plan: str) -> int:
    raw = git_text(repo, "show", f"{commit}:{DECLARATION}")
    if raw is None:
        return 0   # a target without the declaration has no exclusive level
    import tempfile
    with tempfile.TemporaryDirectory(prefix="levels-gates-") as tmp:
        file = Path(tmp) / DECLARATION
        file.write_text(raw, encoding="utf-8")
        data = load_or_exit(file)
    if isinstance(data, int):
        return data
    gates = {}
    for name in (git_text(repo, "ls-tree", "--name-only", commit, f"plans/{plan}/steps/") or "").split():
        text = git_text(repo, "show", f"{commit}:{name}")
        meta = pick_step.parse(text or "")
        if meta.get("status") != "done" and meta.get("gate") and meta.get("agent") not in ("operator", "script"):
            gates[Path(name).stem] = meta["gate"]
    clashes = gate_clashes(data, gates)
    for sid, command, level in clashes:
        print(f"levels: step {sid}: the gate runs '{command}', a command of the exclusive level '{level}'. "
              "More than one job runs steps at the same time, so a timed check in a gate has no quiet host. "
              f"Move the command to a level of {DECLARATION} (the driver runs it alone), or run the plan with jobs 1.")
    return 1 if clashes else 0


def cmd_owed(file: Path, args: list[str]) -> int:
    test_level = None
    if args[:1] == ["--test-level"]:
        if len(args) < 2 or args[1] not in DECLARED:
            print("levels: --test-level needs regression or full", file=sys.stderr)
            return 2
        test_level, args = args[1], args[2:]
    if not file.exists():
        print("level=focused")
        print("rule=none")
        print("compare_ids=false")
        print("flag=missing-declaration")
        return 0
    data = load_or_exit(file)
    if isinstance(data, int):
        return data
    result = owed(data, file, args, test_level)
    print(f"level={result['level']}")
    print(f"rule={result['rule']}")
    print(f"compare_ids={'true' if result['compare_ids'] else 'false'}")
    return 0


def load_or_exit(file: Path):
    try:
        return load(file)
    except Invalid as e:
        print(f"levels: invalid {file}:\n{e}", file=sys.stderr)
        return 1
    except tomllib.TOMLDecodeError as e:
        print(f"levels: invalid {file}: {e}", file=sys.stderr)
        return 1
    except (OSError, UnicodeDecodeError) as e:
        print(f"levels: cannot read {file}: {e}", file=sys.stderr)
        return 2


def main(argv: list[str]) -> int:
    if argv[1:2] == ["exclusive-gates"]:
        if len(argv) != 5:
            print(__doc__, file=sys.stderr)
            return 2
        return cmd_exclusive_gates(*argv[2:5])
    if len(argv) < 3 or argv[1] not in ("validate", "owed", "digest", "show"):
        print(__doc__, file=sys.stderr)
        return 2
    cmd, file, rest = argv[1], Path(argv[2]), argv[3:]
    if cmd == "owed":
        return cmd_owed(file, rest)
    if cmd == "show" and len(rest) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    if cmd in ("validate", "digest") and rest:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        raw = file.read_bytes()
    except OSError as e:
        print(f"levels: cannot read {file}: {e}", file=sys.stderr)
        return 2
    data = load_or_exit(file)
    if isinstance(data, int):
        return data
    if cmd == "validate":
        print(f"levels: ok {file}")
    elif cmd == "digest":
        print(f"file {hashlib.sha256(raw).hexdigest()}")
        for name in DECLARED:
            if name in data["levels"]:
                print(f"{name} {commands_digest(data['levels'][name])}")
    else:
        name = rest[0]
        if name not in data["levels"]:
            print(f"levels: level '{name}' is not declared in {file}", file=sys.stderr)
            return 1
        lv = data["levels"][name]
        print(json.dumps({"commands": lv["commands"], "timeout_minutes": lv.get("timeout_minutes"),
                          "exclusive": lv.get("exclusive", False), "ids": lv.get("ids")}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

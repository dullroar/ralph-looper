#!/usr/bin/env python3
"""Example generator and verifier for the parallel plan. Standard library only.

Run from the repository root. The plan folder is the parent of this script's folder.

Usage:
  registry.py fragment NAME        write fragments/NAME.json from src/NAME.csv
  registry.py check-fragment NAME  fail if fragments/NAME.json is missing or stale
  registry.py build                write out/registry.json from all fragments
  registry.py check                fail if out/registry.json is missing or stale
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

PLAN = Path(__file__).resolve().parents[1]
# Protected expectation: each producer in this list must supply a fragment.
PRODUCERS = ("api", "web")


def fragment_path(name: str) -> Path:
    return PLAN / "fragments" / f"{name}.json"


def render(data: object) -> str:
    return json.dumps(data, indent=2) + "\n"


def fragment_text(name: str) -> str:
    with open(PLAN / "src" / f"{name}.csv", encoding="utf-8", newline="") as f:
        return render([[row["key"], row["value"]] for row in csv.DictReader(f)])


def registry_text() -> str:
    merged: dict[str, str] = {}
    owner: dict[str, str] = {}
    for name in PRODUCERS:
        path = fragment_path(name)
        if not path.is_file():
            raise SystemExit(f"FAIL missing producer: {name}")
        for key, value in json.loads(path.read_text(encoding="utf-8")):
            if key in merged:
                raise SystemExit(f"FAIL duplicate key: {key} ({owner[key]} and {name})")
            merged[key], owner[key] = value, name
    return render(dict(sorted(merged.items())))


def write(path: Path, text: str) -> None:
    path.parent.mkdir(exist_ok=True)
    path.write_text(text, encoding="utf-8")


def compare(path: Path, expected: str) -> int:
    if path.is_file() and path.read_text(encoding="utf-8") == expected:
        print(f"ok {path.name}")
        return 0
    print(f"FAIL missing or stale: {path.name}")
    return 1


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[1] in PRODUCERS:
        command, name = argv
        if command == "fragment":
            write(fragment_path(name), fragment_text(name))
            return 0
        if command == "check-fragment":
            return compare(fragment_path(name), fragment_text(name))
    if argv == ["build"]:
        write(PLAN / "out" / "registry.json", registry_text())
        return 0
    if argv == ["check"]:
        return compare(PLAN / "out" / "registry.json", registry_text())
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

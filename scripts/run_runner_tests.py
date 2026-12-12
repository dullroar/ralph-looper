#!/usr/bin/env python3
"""Run the Python runner test inventory.

Run me when: I need to run one CI group of Python runner tests.
"""
import argparse
import importlib.util
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
SPECIAL = {
    "long-run": ["test_long_run.py", "test_runbook.py", "test_explain_batch.py"],
    "resume": ["test_resume_amendment.py", "test_check_records.py",
               "test_secret_guard.py", "test_review_cycle.py"],
}
REQUIRED = {
    "test_check_records.py", "test_explain_batch.py", "test_fanout.py",
    "test_long_run.py", "test_plan_preflight.py", "test_report.py",
    "test_resume_amendment.py", "test_review_cycle.py", "test_runbook.py",
    "test_secret_guard.py", "test_target_preflight.py", "test_runner_inventory.py",
}
MANUAL = {"test_report.py"}


def inventory(test_dir, special=SPECIAL, required=REQUIRED):
    found = {p.name for p in test_dir.glob("test_*.py") if p.is_file()}
    assigned = [name for names in special.values() for name in names]
    if len(assigned) != len(set(assigned)):
        raise ValueError("duplicate test assignment")
    missing = (set(assigned) | required) - found
    if missing:
        raise ValueError("missing test files: " + ", ".join(sorted(missing)))
    groups = {name: sorted(files) for name, files in special.items()}
    groups["default"] = sorted(found - set(assigned))
    if any(not files for files in groups.values()):
        raise ValueError("empty test group")
    return groups


def run_file(path):
    if path.name in MANUAL:
        return subprocess.call([sys.executable, str(path)])
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    suite = unittest.defaultTestLoader.loadTestsFromModule(module)
    if suite.countTestCases() == 0:
        print(f"No unittest cases in {path.name}", file=sys.stderr)
        return 1
    return 0 if unittest.TextTestRunner(verbosity=1).run(suite).wasSuccessful() else 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("group", choices=[*SPECIAL, "default"])
    args = parser.parse_args()
    try:
        files = inventory(ROOT / "tests")[args.group]
    except ValueError as error:
        parser.error(str(error))
    for name in files:
        print(f"Running {name}", flush=True)
        result = subprocess.call([sys.executable, __file__, "--file", name])
        if result:
            return result
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--file":
        try:
            names = {name for group in inventory(ROOT / "tests").values() for name in group}
            if sys.argv[2] not in names:
                raise ValueError("file is not in the test inventory")
            sys.exit(run_file(ROOT / "tests" / sys.argv[2]))
        except ValueError as error:
            print(error, file=sys.stderr)
            sys.exit(2)
    sys.exit(main())

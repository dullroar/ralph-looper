#!/usr/bin/env python3
"""Test runner inventory and workflow failure routing."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("runner_inventory", ROOT / "scripts/run_runner_tests.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class Inventory(unittest.TestCase):
    def test_real_inventory_covers_each_file_once(self):
        groups = runner.inventory(ROOT / "tests")
        files = [name for group in groups.values() for name in group]
        self.assertEqual(len(files), len(set(files)))
        self.assertEqual(set(files), {p.name for p in (ROOT / "tests").glob("test_*.py")})
        self.assertIn("test_report.py", groups["default"])
        self.assertIn("test_plan_preflight.py", groups["default"])

    def test_new_missing_duplicate_and_empty(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("test_a.py", "test_b.py", "test_new.py"):
                (root / name).touch()
            special = {"a": ["test_a.py"]}
            self.assertEqual(runner.inventory(root, special, {"test_b.py"})["default"],
                             ["test_b.py", "test_new.py"])
            with self.assertRaisesRegex(ValueError, "missing"):
                runner.inventory(root, special, {"test_missing.py"})
            with self.assertRaisesRegex(ValueError, "duplicate"):
                runner.inventory(root, {"a": ["test_a.py"], "b": ["test_a.py"]}, set())
            with self.assertRaisesRegex(ValueError, "empty"):
                runner.inventory(root, {"a": []}, set())

    def test_empty_unittest_file_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test_empty.py"
            path.write_text("import unittest\n", encoding="utf-8")
            self.assertEqual(runner.run_file(path), 1)

    def test_discovery_supports_dataclasses_and_sibling_imports(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "helper.py").write_text("VALUE = 7\n", encoding="utf-8")
            path = root / "test_sample.py"
            path.write_text(
                "from dataclasses import dataclass\nimport unittest\nfrom helper import VALUE\n"
                "@dataclass\nclass Item:\n    value: int\n"
                "class Sample(unittest.TestCase):\n"
                "    def test_value(self):\n        self.assertEqual(Item(VALUE).value, 7)\n",
                encoding="utf-8")
            self.assertEqual(runner.run_file(path), 0)

    def test_workflow_aggregate_routes_all_results(self):
        workflow = (ROOT / ".github/workflows/context.yml").read_text(encoding="utf-8")
        aggregate = workflow.split("  runner-tests:\n", 1)[1]
        self.assertIn("if: always()", aggregate)
        self.assertIn("needs: [controls, check, runner-python, runner-mixed]", aggregate)
        for var, job in (("CONTROLS", "controls"), ("CHECK", "check"),
                         ("PYTHON", "runner-python"), ("MIXED", "runner-mixed")):
            self.assertIn(f"{var}: ${{{{ needs.{job}.result }}}}", aggregate)
        command = next(line.strip()[5:] for line in aggregate.splitlines() if line.strip().startswith("run: "))
        environment = dict(os.environ, CONTROLS="success", CHECK="success", PYTHON="success", MIXED="success")
        self.assertEqual(subprocess.call(command, shell=True, env=environment), 0)
        for var in ("CONTROLS", "CHECK", "PYTHON", "MIXED"):
            for result in ("failure", "skipped", "cancelled", ""):
                self.assertNotEqual(subprocess.call(command, shell=True, env=dict(environment, **{var: result})), 0)
        self.assertIn("command -v pwsh && bash tests/run-pwsh.sh", workflow)
        self.assertIn("group: [long-run, resume]", workflow)
        self.assertIn("command -v pwsh\n", workflow)
        self.assertEqual(workflow.count("fetch-depth: 0"), 4)

    def test_file_helper_rejects_paths_outside_inventory(self):
        result = subprocess.run([sys.executable, str(ROOT / "scripts/run_runner_tests.py"),
                                 "--file", "../scripts/check_context.py"], capture_output=True)
        self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()

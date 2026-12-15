#!/usr/bin/env python3
"""Run me when: you change a tool in plans/test-scheduling/pilot/ (audit.py, measure.py, probe.py or common.py).

Tests the three pilot tools against a scratch target with a small unittest suite, a shared fixture and a workflow file.
No model, no network, no credential. Needs git, bash, flock, python3 and the driver `ralph-looper` of this checkout.

Cases: a passing audit; a failing audit (unequal IDs); a report that does not match its summary; a measurement that is
faster and keeps the IDs; a measurement where the new schedule is not faster (the record must say so); a probe with both
faults and two exclusive checks; a record path inside the target; and a target that stays unchanged."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
PILOT = HERE / "plans" / "test-scheduling" / "pilot"
IDENT = dict(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")

FILES = {
    "src/core.py": "VALUE = 1\n",
    "docs/a.txt": "alpha\n",
    "docs/b.txt": "beta\n",
    "tests/fixtures/data.txt": "one\ntwo\nthree\n",
    "tests/test_core.py": (
        "import sys\nimport unittest\nfrom pathlib import Path\n\nROOT = Path(__file__).resolve().parent.parent\n"
        "sys.path.insert(0, str(ROOT / 'src'))\nimport core\n\n\nclass Core(unittest.TestCase):\n"
        "    def test_value(self):\n        self.assertEqual(core.VALUE, 1)\n\n"
        "    def test_fixture(self):\n"
        "        rows = [x for x in (ROOT / 'tests' / 'fixtures' / 'data.txt').read_text().splitlines()\n"
        "                if x and not x.startswith('#')]\n        self.assertEqual(len(rows), 3)\n"),
    ".github/workflows/ci.yml": (
        "name: ci\non: [push]\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v4\n"
        "      - run: python3 -m unittest discover -v -s tests\n      - run: |\n          echo one\n          echo two\n"),
}
FULL = "python3 -m unittest discover -v -s tests 2>&1"
SLOW_FULL = "sleep 1 && " + FULL   # a suite that takes time, so the saved runs show in the wall time
REGRESSION = "python3 -m unittest discover -s tests"
COMMON = ["--fixture-file", "tests/fixtures/data.txt", "--files", "docs/a.txt", "docs/b.txt", "src/core.py"]


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True,
                          env=dict(os.environ, **IDENT)).stdout.strip()


def tool(name, *args, timeout=900):
    return subprocess.run([sys.executable, str(PILOT / name), *args], capture_output=True, text=True, timeout=timeout,
                          env=dict(os.environ, **IDENT))


def field(record: str, key: str) -> str:
    found = re.search(rf"^{re.escape(key)}: (.*)$", record, re.M)
    return found[1] if found else ""


class PilotTools(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="pilot-tools-")
        cls.addClassCleanup(tmp.cleanup)
        cls.tmp = Path(tmp.name).resolve()
        cls.target = cls.tmp / "target"
        cls.target.mkdir()
        git(cls.target, "init", "-q", "-b", "main")
        for rel, text in FILES.items():
            f = cls.target / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text)
        (cls.target / ".gitignore").write_text("__pycache__/\n")
        git(cls.target, "add", "-A")
        git(cls.target, "commit", "-q", "-m", "target")
        cls.head = git(cls.target, "rev-parse", "HEAD")
        cls.records = cls.tmp / "records"
        cls.records.mkdir()

    def record(self, name: str) -> Path:
        return self.records / f"{name}.md"

    def assertTargetUnchanged(self) -> None:
        self.assertEqual(git(self.target, "status", "--porcelain", "--ignored"), "", "the tool changed the target")
        self.assertEqual(git(self.target, "rev-parse", "HEAD"), self.head)
        self.assertEqual(git(self.target, "branch", "--list"), "* main")

    # ---- audit ----
    def test_audit_passes_and_records_each_field(self) -> None:
        out = self.record("audit-ok")
        run = tool("audit.py", "--target", str(self.target), "--suite-cmd", FULL, "--out", str(out))
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        text = out.read_text()
        self.assertEqual(field(text, "base-commit"), self.head)
        self.assertRegex(field(text, "python-version"), r"^3\.\d+")
        self.assertIn("ci-command: ci.yml: python3 -m unittest discover -v -s tests", text)
        self.assertIn("ci-command: ci.yml: echo two", text)
        for n in (1, 2, 3):
            self.assertRegex(field(text, f"run-{n}-seconds"), r"^\d")
            self.assertEqual(field(text, f"run-{n}-exit"), "0")
            self.assertEqual(field(text, f"run-{n}-ids"), "2")
        self.assertEqual(field(text, "ids-equal"), "yes")
        self.assertEqual(field(text, "report-split"), "no")
        self.assertEqual(field(text, "result"), "pass")
        self.assertTargetUnchanged()

    def test_audit_fails_when_the_ids_differ(self) -> None:
        out = self.record("audit-unequal")
        suite = ("python3 -c \"import time; n = time.time_ns(); print(f'test_a (m.C.test_a) ... ok'); "
                 "print(f'test_{n} (m.C.test_{n}) ... ok'); print(); print('Ran 2 tests in 0.0s'); print(); print('OK')\"")
        run = tool("audit.py", "--target", str(self.target), "--suite-cmd", suite, "--out", str(out))
        self.assertEqual(run.returncode, 1, run.stdout + run.stderr)
        text = out.read_text()
        self.assertEqual(field(text, "ids-equal"), "no")
        self.assertIn("id-differs: ", text)
        self.assertTrue(field(text, "result").startswith("fail"), text)
        self.assertIn("the ID lists differ", text)

    def test_audit_fails_when_the_report_does_not_match_its_summary(self) -> None:
        out = self.record("audit-split")
        suite = "printf 'test_a (m.C.test_a) ... ok\\n\\nRan 3 tests in 0.0s\\n\\nOK\\n'"
        run = tool("audit.py", "--target", str(self.target), "--suite-cmd", suite, "--out", str(out))
        self.assertEqual(run.returncode, 2, run.stdout + run.stderr)
        text = out.read_text()
        self.assertEqual(field(text, "report-split"), "yes")
        self.assertIn("inventory does not match the suite summary", text)
        self.assertIn("report-split-action: ", text)
        self.assertTrue(field(text, "result").startswith("fail"), text)

    def test_audit_fails_when_the_suite_fails(self) -> None:
        out = self.record("audit-red")
        suite = "printf 'test_a (m.C.test_a) ... FAIL\\n\\nRan 1 test in 0.0s\\n\\nFAILED (failures=1)\\n'; exit 1"
        run = tool("audit.py", "--target", str(self.target), "--suite-cmd", suite, "--out", str(out))
        self.assertNotEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn("exit 1", field(out.read_text(), "result"))

    def test_the_record_path_must_not_overwrite_the_target(self) -> None:
        for bad in ("src/core.py", ".git/audit.md"):
            run = tool("audit.py", "--target", str(self.target), "--suite-cmd", FULL, "--out", str(self.target / bad))
            self.assertEqual(run.returncode, 2, run.stdout + run.stderr)
            self.assertIn("record file", run.stderr)
        self.assertEqual((self.target / "src/core.py").read_text(), "VALUE = 1\n")
        self.assertTargetUnchanged()

    def test_the_record_may_be_a_new_file_in_the_target(self) -> None:
        out = self.target / "records" / "audit.md"
        try:
            run = tool("audit.py", "--target", str(self.target), "--suite-cmd", FULL, "--out", str(out))
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertEqual(field(out.read_text(), "result"), "pass")
            self.assertEqual(git(self.target, "status", "--porcelain", "--ignored"), "?? records/")
        finally:
            out.unlink(missing_ok=True)
            out.parent.rmdir()
        self.assertTargetUnchanged()

    # ---- measure ----
    def measure(self, name: str, *extra, repeats="1") -> tuple[subprocess.CompletedProcess, str]:
        out = self.record(name)
        run = tool("measure.py", "--target", str(self.target), "--out", str(out), "--repeats", repeats, *COMMON, *extra)
        return run, out.read_text() if out.exists() else ""

    def test_measure_counts_both_arms_and_keeps_the_ids(self) -> None:
        run, text = self.measure("measure-ok", "--full-cmd", SLOW_FULL, "--regression-cmd", REGRESSION, "--ids", "unittest-verbose",
                                 "--regression-every", "3", repeats="2")
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr + text)
        rows = re.findall(r"^\| (full|new) \| (\d) \| (\d+) \| (\d)/6 \| (\d+) \| (\d+) \| ([\d.]+) \|$", text, re.M)
        self.assertEqual(len(rows), 4, text)
        baseline = [r for r in rows if r[0] == "full"]
        new = [r for r in rows if r[0] == "new"]
        for r in rows:
            self.assertEqual((r[2], r[3]), ("0", "6"), text)
        for r in baseline:
            self.assertGreaterEqual(int(r[4]), 6, text)   # the full command in each gate
            self.assertEqual(r[5], "0")
        for r in new:
            self.assertEqual((r[4], r[5]), ("3", "2"), text)   # fixture step before and after, acceptance; 2 checkpoints
        self.assertEqual(field(text, "acceptance-ids-equal"), "yes")
        self.assertRegex(field(text, "full-run-reduction-percent"), r"^\d")
        self.assertGreaterEqual(float(field(text, "full-run-reduction-percent")), 50.0)
        self.assertEqual(field(text, "median-faster"), "yes", text)
        self.assertEqual(field(text, "criterion-7"), "met", text)
        self.assertIn("median-full: ", text)
        self.assertIn("median-new: ", text)
        self.assertTargetUnchanged()

    def test_measure_says_when_the_new_schedule_is_not_faster(self) -> None:
        # A free full command and a slow regression command with a checkpoint after each merge: the new schedule loses.
        run, text = self.measure("measure-slow", "--full-cmd", "true", "--regression-cmd", "sleep 2", "--regression-every", "1")
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr + text)
        self.assertEqual(field(text, "median-faster"), "no", text)
        self.assertTrue(field(text, "criterion-7").startswith("not met"), text)
        self.assertIn("not faster", field(text, "criterion-7"))
        self.assertIn("not faster", run.stdout)
        self.assertTargetUnchanged()

    def test_measure_reports_a_run_that_did_not_finish(self) -> None:
        run, text = self.measure("measure-red", "--full-cmd", "false")
        self.assertEqual(run.returncode, 1, run.stdout + run.stderr + text)
        self.assertIn("run-failed: ", text)
        self.assertTrue(field(text, "criterion-7").startswith("not met"), text)

    def test_measure_needs_a_full_command(self) -> None:
        run, _ = self.measure("measure-none")
        self.assertEqual(run.returncode, 2, run.stdout + run.stderr)
        self.assertIn("no full command", run.stderr)

    # ---- probe ----
    def test_probe_catches_both_faults_and_the_exclusive_checks_do_not_overlap(self) -> None:
        out = self.record("probe-ok")
        run = tool("probe.py", "--target", str(self.target), "--out", str(out), *COMMON, "--full-cmd", FULL,
                   "--regression-cmd", REGRESSION, "--ids", "unittest-verbose",
                   "--fixture-break", "echo broken > tests/fixtures/data.txt",
                   "--cross-file", "src/core.py", "--cross-break", "echo 'VALUE = 2' > src/core.py", "--hold", "1")
        text = out.read_text() if out.exists() else ""
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr + text)
        self.assertEqual(field(text, "fixture-fault-caught-at"), "escalation-before-merge")
        self.assertEqual(field(text, "fixture-fault-exit"), "11")
        self.assertEqual(field(text, "fixture-fault-merged"), "no")
        self.assertEqual(field(text, "cross-fault-caught-at"), "regression-checkpoint")
        self.assertEqual(field(text, "cross-fault-exit"), "13")
        self.assertEqual(field(text, "cross-fault-named-merge"), "02-edit")
        self.assertEqual(field(text, "exclusive-overlaps"), "0")
        self.assertRegex(field(text, "exclusive-lock-wait-ms"), r"alpha \d+, beta \d+")
        waits = [int(x) for x in re.findall(r"\d+", field(text, "exclusive-lock-wait-ms"))]
        self.assertGreater(max(waits), 500, "one driver must have waited for the other")
        self.assertRegex(field(text, "exclusive-duration-alone-seconds"), r"^\d")
        self.assertIn("under-load", text)
        self.assertEqual(field(text, "result"), "pass")
        self.assertTargetUnchanged()

    def test_probe_fails_when_a_fault_is_not_a_fault(self) -> None:
        out = self.record("probe-weak")
        run = tool("probe.py", "--target", str(self.target), "--out", str(out), *COMMON, "--full-cmd", FULL,
                   "--regression-cmd", REGRESSION, "--fixture-break", "true",
                   "--cross-file", "src/core.py", "--cross-break", "true", "--hold", "0")
        text = out.read_text() if out.exists() else ""
        self.assertEqual(run.returncode, 1, run.stdout + run.stderr + text)
        self.assertEqual(field(text, "fixture-fault-caught-at"), "not caught")
        self.assertEqual(field(text, "cross-fault-caught-at"), "not caught")
        self.assertEqual(field(text, "result"), "fail")

    def test_probe_needs_a_regression_command(self) -> None:
        run = tool("probe.py", "--target", str(self.target), "--out", str(self.record("probe-none")), *COMMON,
                   "--full-cmd", FULL, "--fixture-break", "true", "--cross-file", "src/core.py", "--cross-break", "true")
        self.assertEqual(run.returncode, 2, run.stdout + run.stderr)
        self.assertIn("regression", run.stderr)


if __name__ == "__main__":
    unittest.main()

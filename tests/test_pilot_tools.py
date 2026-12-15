#!/usr/bin/env python3
"""Run me when: you change a tool in plans/archive/test-scheduling/pilot/ (audit.py, measure.py, probe.py or common.py).

Tests the three pilot tools against a scratch target with a small unittest suite, a shared fixture and a workflow file.
No model, no network, no credential. Needs git, bash, flock, python3 and the driver `ralph-looper` of this checkout.

Cases: a passing audit; a failing audit (unequal IDs); a report that does not match its summary; a measurement that is
faster and keeps the IDs; a measurement where the new schedule is not faster (the record must say so); a probe with both
faults and two exclusive checks; a record path inside the target; and a target that stays unchanged."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

# The scratch repositories commit with this identity; a CI runner has no global git identity.
for _k, _v in (("GIT_AUTHOR_NAME", "t"), ("GIT_AUTHOR_EMAIL", "t@example.com"),
               ("GIT_COMMITTER_NAME", "t"), ("GIT_COMMITTER_EMAIL", "t@example.com")):
    os.environ.setdefault(_k, _v)

HERE = Path(__file__).resolve().parent.parent
PILOT = HERE / "plans" / "archive" / "test-scheduling" / "pilot"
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
BUILD_INDEXES = '''"""Generate plans/AGENTS.md from the plan folders. `--check` fails if the file is stale."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def render() -> str:
    out = ["# Plans", ""]
    for plan in sorted(p for p in (ROOT / "plans").glob("*/plan.md")):
        gist = [x for x in plan.read_text().splitlines() if x.startswith("gist:")]
        out.append(f"- {plan.parent.name}: {gist[0] if gist else 'no gist'}")
    return "\\n".join(out) + "\\n"


if __name__ == "__main__":
    index = ROOT / "plans" / "AGENTS.md"
    if "--check" in sys.argv:
        if not index.is_file() or index.read_text() != render():
            print("plans/AGENTS.md is stale: run scripts/build_indexes.py")
            sys.exit(1)
    else:
        index.parent.mkdir(exist_ok=True)
        index.write_text(render())
'''
CHECK_CONTEXT = '''"""The context check: generated indexes are fresh, and no tracked file has an absolute home or temporary path."""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PERSONAL = re.compile(r"(/home/[^/\\s]+|/Users/[^/\\s]+|/root/|/tmp/|/var/folders/|[A-Za-z]:\\\\Users)")


def main() -> int:
    if subprocess.run([sys.executable, str(ROOT / "scripts" / "build_indexes.py"), "--check"]).returncode != 0:
        return 1
    bad = []
    for name in subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.splitlines():
        f = ROOT / name
        if name.startswith("scripts/") or not f.is_file():
            continue
        for found in PERSONAL.findall(f.read_text(errors="ignore")):
            bad.append(f"{name}: absolute path {found}")
    print("\\n".join(bad))
    return 1 if bad else 0


sys.exit(main())
'''
FILES["scripts/build_indexes.py"] = BUILD_INDEXES
FILES["scripts/check_context.py"] = CHECK_CONTEXT
FILES["tests/test_context.py"] = (
    "import subprocess\nimport sys\nimport unittest\nfrom pathlib import Path\n\nROOT = Path(__file__).resolve().parent.parent\n\n\n"
    "class Context(unittest.TestCase):\n    def test_context_check(self):\n"
    "        run = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'check_context.py')], cwd=ROOT,\n"
    "                             capture_output=True, text=True)\n        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)\n")
FILES["tests/test_levels_parity.py"] = (
    "import tomllib\nimport unittest\nfrom pathlib import Path\n\nROOT = Path(__file__).resolve().parent.parent\n\n\n"
    "class Parity(unittest.TestCase):\n    def test_declaration_matches_ci(self):\n"
    "        full = tomllib.loads((ROOT / 'test-levels.toml').read_text())['levels']['full']\n"
    "        workflow = (ROOT / full['ci_workflow']).read_text()\n"
    "        for command in full['ci_only']:\n            self.assertIn(command, workflow)\n"
    "        self.assertTrue(full['commands'])\n")
FULL = "python3 -m unittest discover -v -s tests 2>&1"
SLOW_FULL = "sleep 3 && " + FULL   # a suite that takes time, so the saved runs outweigh the schedule overhead on a slow CI host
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


def declaration(full: str | None, regression: str | None, ids: bool, exclusive: bool = True) -> str | None:
    """A test-levels.toml like the one of a real target: all keys, also `ci_workflow`, `ci_only` and an `escalate` rule."""
    if full is None:
        return None
    out = ["schema_version = 1", ""]
    if regression:
        out += ["[levels.regression]", f"commands = {json.dumps([regression])}", "timeout_minutes = 5", ""]
    out += ["[levels.full]", "commands = [", f"  {json.dumps(full)},", "]", "timeout_minutes = 10",
            f"exclusive = {'true' if exclusive else 'false'}"]
    if ids:
        out.append('ids = "unittest-verbose"')
    out += ['ci_workflow = ".github/workflows/ci.yml"', 'ci_only = ["echo two"]', "",
            "[[escalate]]", 'reason = "the shared fixture serves many tests"', 'paths = ["tests/fixtures/**"]',
            'level = "full"', f"compare_ids = {'true' if ids else 'false'}", ""]
    return "\n".join(out)


def make_target(path: Path, full: str | None, regression: str | None, ids: bool = True, exclusive: bool = True) -> str:
    """A scratch target with its own declaration (none if FULL is None). Returns the head commit."""
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    files = dict(FILES)
    text = declaration(full, regression, ids, exclusive)
    if text:
        files["test-levels.toml"] = text
    for rel, body in files.items():
        f = path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(body)
    (path / ".gitignore").write_text("__pycache__/\n")
    subprocess.run([sys.executable, "scripts/build_indexes.py"], cwd=path, check=True,
                   env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    git(path, "add", "-A")
    git(path, "commit", "-q", "-m", "target")
    return git(path, "rev-parse", "HEAD")


class PilotTools(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="pilot-tools-")
        cls.addClassCleanup(tmp.cleanup)
        cls.tmp = Path(tmp.name).resolve()
        cls.target = cls.tmp / "target"
        cls.head = make_target(cls.target, FULL, REGRESSION)
        cls.records = cls.tmp / "records"
        cls.records.mkdir()
        cls.variants = 0

    def variant(self, full, regression, ids=False, exclusive=True) -> Path:
        """A new target with other level commands in its declaration."""
        type(self).variants += 1
        path = self.tmp / f"variant-{self.variants}"
        make_target(path, full, regression, ids, exclusive)
        return path

    def record(self, name: str) -> Path:
        return self.records / f"{name}.md"

    def assertTargetUnchanged(self, target: Path | None = None) -> None:
        target = target or self.target
        self.assertEqual(git(target, "status", "--porcelain", "--ignored"), "", "the tool changed the target")
        self.assertEqual(git(target, "branch", "--list"), "* main")
        if target == self.target:
            self.assertEqual(git(target, "rev-parse", "HEAD"), self.head)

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
            self.assertEqual(field(text, f"run-{n}-ids"), "4")   # two core tests, the context check, the parity test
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

    def test_audit_reads_a_pytest_log(self) -> None:
        def suite(passed: int) -> str:
            # `%s` keeps printf from reading the `%` of the progress marks.
            return ("printf '%s\\n' 'tests/t.py::test_a PASSED [ 50%]' 'tests/t.py::test_b[x-y] FAILED [100%]' "
                    f"'=== 1 failed, {passed} passed in 0.1s ==='")
        ok = self.record("audit-pytest")
        run = tool("audit.py", "--target", str(self.target), "--suite-cmd", suite(1),
                   "--ids", "pytest-verbose", "--out", str(ok))
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        text = ok.read_text()
        self.assertEqual(field(text, "id-format"), "pytest-verbose")
        self.assertEqual(field(text, "run-1-ids"), "2")
        self.assertEqual(field(text, "report-split"), "no")
        bad = self.record("audit-pytest-split")
        run = tool("audit.py", "--target", str(self.target), "--suite-cmd", suite(2),
                   "--ids", "pytest-verbose", "--out", str(bad))
        self.assertEqual(run.returncode, 2, run.stdout + run.stderr)
        self.assertEqual(field(bad.read_text(), "report-split"), "yes")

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
    def measure(self, name: str, *extra, repeats="1", target=None) -> tuple[subprocess.CompletedProcess, str]:
        out = self.record(name)
        run = tool("measure.py", "--target", str(target or self.target), "--out", str(out), "--repeats", repeats,
                   *COMMON, *extra)
        return run, out.read_text() if out.exists() else ""

    def test_measure_counts_both_arms_and_keeps_the_ids(self) -> None:
        target = self.variant(SLOW_FULL, REGRESSION, ids=True)
        run, text = self.measure("measure-ok", "--full-cmd", SLOW_FULL, "--regression-cmd", REGRESSION, "--ids", "unittest-verbose",
                                 "--regression-every", "3", repeats="2", target=target)
        self.assertIn("baseline-runner-commit: 2791d4af56684bdeb22976959b17341b9b688ea6", text)
        self.assertRegex(text, r"new-runs-repeat-1: full acceptance 1, full escalation 2, regression checkpoint 2")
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
        self.assertTargetUnchanged(target)

    def test_measure_says_when_the_new_schedule_is_not_faster(self) -> None:
        # A free full command and a slow regression command with a checkpoint after each merge: the new schedule loses.
        target = self.variant("true", "sleep 2")
        run, text = self.measure("measure-slow", "--full-cmd", "true", "--regression-cmd", "sleep 2", "--regression-every", "1",
                                 target=target)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr + text)
        self.assertEqual(field(text, "median-faster"), "no", text)
        self.assertTrue(field(text, "criterion-7").startswith("not met"), text)
        self.assertIn("not faster", field(text, "criterion-7"))
        self.assertIn("not faster", run.stdout)
        self.assertTargetUnchanged(target)

    def test_measure_reports_a_run_that_did_not_finish(self) -> None:
        run, text = self.measure("measure-red", "--full-cmd", "false", target=self.variant("false", None))
        self.assertEqual(run.returncode, 1, run.stdout + run.stderr + text)
        self.assertIn("run-failed: ", text)
        self.assertTrue(field(text, "criterion-7").startswith("not met"), text)

    def test_measure_needs_a_full_command(self) -> None:
        run, _ = self.measure("measure-none", target=self.variant(None, None))
        self.assertEqual(run.returncode, 2, run.stdout + run.stderr)
        self.assertIn("no full command", run.stderr)

    def test_the_tools_use_the_declaration_as_it_is(self) -> None:
        run, _ = self.measure("measure-other-cmd", "--full-cmd", "true")
        self.assertEqual(run.returncode, 2, run.stdout + run.stderr)
        self.assertIn("--full-cmd differs from test-levels.toml", run.stderr)

    def test_measure_needs_an_existing_baseline_commit(self) -> None:
        run, _ = self.measure("measure-no-baseline", "--baseline-commit", "0" * 40)
        self.assertEqual(run.returncode, 2, run.stdout + run.stderr)
        self.assertIn("baseline commit does not exist", run.stderr)
        self.assertIn("0" * 40, run.stderr)
        self.assertTargetUnchanged()

    def test_a_fixture_that_matches_no_escalate_rule_is_an_error(self) -> None:
        bad = ["--fixture-file", "docs/a.txt"]
        out = self.record("measure-no-rule")
        run = tool("measure.py", "--target", str(self.target), "--out", str(out), "--repeats", "1", *bad)
        self.assertEqual(run.returncode, 2, run.stdout + run.stderr)
        self.assertIn("docs/a.txt", run.stderr)
        self.assertIn("matches no escalate rule", run.stderr)
        self.assertIn("tests/fixtures/**", run.stderr)
        run = tool("probe.py", "--target", str(self.target), "--out", str(out), *bad, "--fixture-break", "true",
                   "--cross-file", "src/core.py", "--cross-break", "true")
        self.assertEqual(run.returncode, 2, run.stdout + run.stderr)
        self.assertIn("matches no escalate rule", run.stderr)
        self.assertTargetUnchanged()

    def test_the_commands_of_a_level_change_and_no_other_key(self) -> None:
        sys.path.insert(0, str(PILOT))
        import common
        text = (self.target / "test-levels.toml").read_text()
        new = common.set_level_commands(text, "full", ['echo "a ] b"', "true"])
        import tomllib
        old, now = tomllib.loads(text), tomllib.loads(new)
        self.assertEqual(now["levels"]["full"]["commands"], ['echo "a ] b"', "true"])
        now["levels"]["full"]["commands"] = old["levels"]["full"]["commands"]
        self.assertEqual(now, old)
        for key in ("ci_workflow", "ci_only", "exclusive", "ids"):
            self.assertIn(key, tomllib.loads(new)["levels"]["full"])

    # ---- probe ----
    def test_probe_catches_both_faults_and_the_exclusive_checks_do_not_overlap(self) -> None:
        out = self.record("probe-ok")
        run = tool("probe.py", "--target", str(self.target), "--out", str(out), *COMMON, "--full-cmd", FULL,
                   "--regression-cmd", REGRESSION, "--ids", "unittest-verbose",
                   "--fixture-break", "echo broken > tests/fixtures/data.txt",
                   "--cross-file", "src/core.py", "--cross-break", "echo 'VALUE = 2' > src/core.py")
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
        self.assertRegex(field(text, "exclusive-exits"), r"^\[0, 0, 0\]$")
        self.assertIn("evidence records", field(text, "exclusive-interval-source"))
        self.assertRegex(field(text, "exclusive-duration-alone-seconds"), r"^\d")
        self.assertIn("under-load", text)
        self.assertEqual(field(text, "result"), "pass")
        self.assertTargetUnchanged()

    def test_overlaps_are_counted_from_the_intervals_of_the_records(self) -> None:
        sys.path.insert(0, str(PILOT))
        import probe

        def rec(ts, *ms):
            return {"ts": ts, "commands": [{"ms": m} for m in ms]}
        a = probe.interval(rec("2026-01-01T00:00:10Z", 4000, 1000))
        self.assertEqual(a[1] - a[0], 5.0)
        # the second check starts at 00:00:07, before the first ended at 00:00:10: one overlap
        b = probe.interval(rec("2026-01-01T00:00:15Z", 8000))
        self.assertEqual(probe.overlaps([a, b]), 1)
        # one after the other, with the precision of the record time: no overlap
        c = probe.interval(rec("2026-01-01T00:00:15Z", 5000))
        self.assertEqual(probe.overlaps([a, c]), 0)
        self.assertEqual(probe.overlaps([c, a]), 0)
        self.assertEqual(probe.overlaps([a]), 0)

    def test_probe_fails_when_a_fault_is_not_a_fault(self) -> None:
        out = self.record("probe-weak")
        run = tool("probe.py", "--target", str(self.target), "--out", str(out), *COMMON, "--full-cmd", FULL,
                   "--regression-cmd", REGRESSION, "--fixture-break", "true",
                   "--cross-file", "src/core.py", "--cross-break", "true")
        text = out.read_text() if out.exists() else ""
        self.assertEqual(run.returncode, 1, run.stdout + run.stderr + text)
        self.assertEqual(field(text, "fixture-fault-caught-at"), "not caught")
        self.assertEqual(field(text, "cross-fault-caught-at"), "not caught")
        self.assertEqual(field(text, "result"), "fail")

    def test_probe_needs_a_regression_command(self) -> None:
        run = tool("probe.py", "--target", str(self.variant(FULL, None)), "--out", str(self.record("probe-none")), *COMMON,
                   "--full-cmd", FULL, "--fixture-break", "true", "--cross-file", "src/core.py", "--cross-break", "true")
        self.assertEqual(run.returncode, 2, run.stdout + run.stderr)
        self.assertIn("regression", run.stderr)


if __name__ == "__main__":
    unittest.main()

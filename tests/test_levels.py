#!/usr/bin/env python3
"""Test lib/levels.py: validation, the owed level, digest and show.

Run: python3 tests/test_levels.py
Uses fixture text and a temporary directory. Costs no tokens.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

# The scratch repositories commit with this identity; a CI runner has no global git identity.
for _k, _v in (("GIT_AUTHOR_NAME", "t"), ("GIT_AUTHOR_EMAIL", "t@example.com"),
               ("GIT_COMMITTER_NAME", "t"), ("GIT_COMMITTER_EMAIL", "t@example.com")):
    os.environ.setdefault(_k, _v)

HERE = Path(__file__).resolve().parent.parent
LEVELS = HERE / "lib" / "levels.py"

VALID = '''
schema_version = 1

[levels.regression]
commands = ["python3 -m unittest discover -s tests"]
timeout_minutes = 10

[levels.full]
commands = ["python3 scripts/secret_guard.py --tracked", "python3 -m unittest discover -s tests -v"]
timeout_minutes = 30
exclusive = true
ids = "unittest-verbose"
ci_workflow = ".github/workflows/context.yml"
ci_only = ["python3 scripts/secret_guard.py --range"]

[[escalate]]
reason = "shared fixtures"
paths = ["tests/fixtures/**", "tests/conftest.py"]
level = "full"
compare_ids = true

[[escalate]]
reason = "test discovery"
paths = ["pyproject.toml", "pytest.ini"]
level = "regression"

[[escalate]]
reason = "security controls"
paths = ["scripts/secret_guard.py", "controls.toml"]
level = "full"

[[escalate]]
reason = "test infrastructure"
paths = [".github/workflows/**", "tests/run.sh"]
level = "full"

[[escalate]]
reason = "broad tests"
paths = ["tests/**"]
level = "regression"

[[contract]]
name = "step-front-matter"
paths = ["lib/pick_step.py"]
check = "python3 tests/test_contracts.py"
consumers = ["repo-template"]
'''


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-I", str(LEVELS), *args], capture_output=True, text=True)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def write(self, text: str, name: str = "test-levels.toml") -> str:
        p = self.dir / name
        p.write_text(text, encoding="utf-8")
        return str(p)

    def owed(self, *paths: str, level: str | None = None, text: str = VALID) -> dict:
        f = self.write(text)
        extra = ["--test-level", level] if level else []
        r = run("owed", f, *extra, *paths)
        self.assertEqual(r.returncode, 0, r.stderr)
        return dict(line.split("=", 1) for line in r.stdout.splitlines())


class Validate(Base):
    def check(self, text: str, code: int, needle: str = "") -> None:
        r = run("validate", self.write(text))
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        self.assertIn(needle, r.stderr)

    def test_valid(self):
        self.check(VALID, 0)

    def test_minimal_valid(self):
        self.check('schema_version = 1\n[levels.full]\ncommands = ["true"]\n', 0)

    def test_bad_schema_version(self):
        self.check(VALID.replace("schema_version = 1", "schema_version = 2"), 1, "schema_version")

    def test_schema_version_must_be_int(self):
        self.check(VALID.replace("schema_version = 1", 'schema_version = "1"'), 1, "schema_version")

    def test_missing_full(self):
        self.check('schema_version = 1\n[levels.regression]\ncommands = ["true"]\n', 1, "levels.full: required")

    def test_unknown_level(self):
        self.check(VALID + '\n[levels.nightly]\ncommands = ["true"]\n', 1, "unknown level")

    def test_focused_is_not_declared(self):
        self.check(VALID + '\n[levels.focused]\ncommands = ["true"]\n', 1, "unknown level")

    def test_unknown_top_key(self):
        self.check(VALID + '\nextra = 1\n', 1, "unknown key 'extra'")

    def test_unknown_level_key(self):
        self.check(VALID.replace("exclusive = true", "exclusive = true\nretries = 3"), 1, "unknown key 'retries'")

    def test_unknown_escalate_key(self):
        self.check(VALID + '\n[[escalate]]\nreason = "x"\npaths = ["a"]\nlevel = "full"\nwhy = 1\n', 1, "unknown key 'why'")

    def test_empty_commands(self):
        self.check(VALID.replace('commands = ["python3 -m unittest discover -s tests"]', "commands = []"), 1, "commands")

    def test_bad_timeout(self):
        self.check(VALID.replace("timeout_minutes = 10", "timeout_minutes = 0"), 1, "timeout_minutes")
        self.check(VALID.replace("timeout_minutes = 10", "timeout_minutes = true"), 1, "timeout_minutes")

    def test_bad_exclusive(self):
        self.check(VALID.replace("exclusive = true", 'exclusive = "yes"'), 1, "exclusive")

    def test_bad_ids(self):
        self.check(VALID.replace('"unittest-verbose"', '"xml"'), 1, "ids")

    def test_good_ids_forms(self):
        self.check(VALID.replace('"unittest-verbose"', '"junit:out/*.xml"'), 0)
        self.check(VALID.replace('"unittest-verbose"', '"lines:out/ids.tsv"'), 0)
        self.check(VALID.replace('"unittest-verbose"', '"pytest-verbose"'), 0)

    def test_bad_ci_only(self):
        self.check(VALID.replace('ci_only = ["python3 scripts/secret_guard.py --range"]', "ci_only = 3"), 1, "ci_only")

    def test_escalate_bad_level(self):
        self.check(VALID.replace('level = "regression"\n\n[[escalate]]\nreason = "security',
                                 'level = "focused"\n\n[[escalate]]\nreason = "security'), 1, "escalate[1].level")

    def test_escalate_missing_paths(self):
        self.check(VALID + '\n[[escalate]]\nreason = "x"\nlevel = "full"\n', 1, ".paths: missing")

    def test_escalate_bad_compare_ids(self):
        self.check(VALID.replace("compare_ids = true", 'compare_ids = "yes"'), 1, "compare_ids")

    def test_escalate_paths_type(self):
        self.check(VALID + '\n[[escalate]]\nreason = "x"\npaths = "a"\nlevel = "full"\n', 1, "paths")

    def test_contract_missing_check(self):
        self.check(VALID.replace('check = "python3 tests/test_contracts.py"\n', ""), 1, "contract[0].check: missing")

    def test_contract_bad_consumers(self):
        self.check(VALID.replace('consumers = ["repo-template"]', "consumers = []"), 1, "consumers")

    def test_not_toml(self):
        self.check("this is [not toml", 1, "invalid")

    def test_unreadable(self):
        r = run("validate", str(self.dir / "absent.toml"))
        self.assertEqual(r.returncode, 2)

    def test_not_utf8(self):
        (self.dir / "bad.toml").write_bytes(b"\xff\xfe\x00")
        self.assertEqual(run("validate", str(self.dir / "bad.toml")).returncode, 2)

    def test_usage(self):
        self.assertEqual(run().returncode, 2)
        self.assertEqual(run("bogus", "x").returncode, 2)


class Owed(Base):
    def test_shared_fixture(self):
        r = self.owed("tests/fixtures/a.json")
        self.assertEqual((r["level"], r["rule"], r["compare_ids"]), ("full", "shared fixtures", "true"))

    def test_test_discovery(self):
        r = self.owed("pyproject.toml")
        self.assertEqual((r["level"], r["rule"], r["compare_ids"]), ("regression", "test discovery", "false"))

    def test_security_controls(self):
        r = self.owed("controls.toml")
        self.assertEqual((r["level"], r["rule"]), ("full", "security controls"))

    def test_test_infrastructure(self):
        r = self.owed(".github/workflows/ci.yml")
        self.assertEqual((r["level"], r["rule"]), ("full", "test infrastructure"))

    def test_two_rules_highest_wins(self):
        r = self.owed("tests/test_a.py", "tests/run.sh")
        self.assertEqual((r["level"], r["rule"]), ("full", "test infrastructure"))
        r = self.owed("tests/run.sh", "tests/test_a.py")
        self.assertEqual((r["level"], r["rule"]), ("full", "test infrastructure"))

    def test_one_path_two_rules(self):
        # tests/run.sh matches "tests/**" (regression) and "tests/run.sh" (full).
        r = self.owed("tests/run.sh")
        self.assertEqual((r["level"], r["rule"]), ("full", "test infrastructure"))

    def test_tie_keeps_first_rule(self):
        text = VALID + '\n[[escalate]]\nreason = "second full"\npaths = ["tests/conftest.py"]\nlevel = "full"\n'
        r = self.owed("tests/conftest.py", text=text)
        self.assertEqual(r["rule"], "shared fixtures")
        self.assertEqual(r["compare_ids"], "true")

    def test_no_rule_matches(self):
        r = self.owed("lib/other.py", "docs/a.md")
        self.assertEqual((r["level"], r["rule"], r["compare_ids"]), ("focused", "none", "false"))
        self.assertNotIn("flag", r)

    def test_no_paths(self):
        self.assertEqual(self.owed()["level"], "focused")

    def test_declaration_changed(self):
        r = self.owed("test-levels.toml")
        self.assertEqual((r["level"], r["rule"]), ("full", "declaration-changed"))

    def test_declaration_with_other_name(self):
        f = self.write(VALID, "other.toml")
        r = run("owed", f, "other.toml")
        self.assertIn("level=full", r.stdout)

    def test_test_level_higher(self):
        r = self.owed("lib/other.py", level="full")
        self.assertEqual((r["level"], r["rule"]), ("full", "test_level"))
        r = self.owed("pyproject.toml", level="full")
        self.assertEqual((r["level"], r["rule"]), ("full", "test_level"))

    def test_test_level_lower(self):
        r = self.owed("controls.toml", level="regression")
        self.assertEqual((r["level"], r["rule"]), ("full", "security controls"))

    def test_test_level_equal_keeps_rule(self):
        r = self.owed("pyproject.toml", level="regression")
        self.assertEqual((r["level"], r["rule"]), ("regression", "test_level"))

    def test_bad_test_level(self):
        f = self.write(VALID)
        self.assertEqual(run("owed", f, "--test-level", "focused", "a").returncode, 2)

    def test_missing_declaration(self):
        r = run("owed", str(self.dir / "absent.toml"), "tests/fixtures/a.json")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("level=focused", r.stdout)
        self.assertIn("flag=missing-declaration", r.stdout)

    def test_invalid_declaration(self):
        f = self.write("schema_version = 9\n")
        self.assertEqual(run("owed", f, "a").returncode, 1)

    def test_glob_stays_in_scope(self):
        self.assertEqual(self.owed("docs/tests/fixtures/a.json")["level"], "focused")


class DigestShow(Base):
    def test_digest(self):
        f = self.write(VALID)
        r = run("digest", f)
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = [ln.split() for ln in r.stdout.splitlines()]
        self.assertEqual([ln[0] for ln in lines], ["file", "regression", "full"])
        self.assertTrue(all(len(ln[1]) == 64 for ln in lines))

    def test_digest_changes_with_commands(self):
        a = run("digest", self.write(VALID)).stdout.splitlines()
        b = run("digest", self.write(VALID.replace("unittest discover -s tests\"", "unittest discover -s lib\""))).stdout.splitlines()
        self.assertNotEqual(a[0], b[0])
        self.assertNotEqual(a[1], b[1])
        self.assertEqual(a[2], b[2])

    def test_digest_ignores_timeout(self):
        a = run("digest", self.write(VALID)).stdout.splitlines()
        b = run("digest", self.write(VALID.replace("timeout_minutes = 10", "timeout_minutes = 11"))).stdout.splitlines()
        self.assertNotEqual(a[0], b[0])
        self.assertEqual(a[1:], b[1:])

    def test_digest_without_regression(self):
        f = self.write('schema_version = 1\n[levels.full]\ncommands = ["true"]\n')
        self.assertEqual([ln.split()[0] for ln in run("digest", f).stdout.splitlines()], ["file", "full"])

    def test_show(self):
        f = self.write(VALID)
        r = run("show", f, "full")
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)
        self.assertEqual(data["timeout_minutes"], 30)
        self.assertIs(data["exclusive"], True)
        self.assertEqual(data["ids"], "unittest-verbose")
        self.assertEqual(len(data["commands"]), 2)

    def test_show_defaults(self):
        data = json.loads(run("show", self.write(VALID), "regression").stdout)
        self.assertIs(data["exclusive"], False)
        self.assertIsNone(data["ids"])

    def test_show_undeclared(self):
        f = self.write('schema_version = 1\n[levels.full]\ncommands = ["true"]\n')
        self.assertEqual(run("show", f, "regression").returncode, 1)
        self.assertEqual(run("show", f, "focused").returncode, 1)

    def test_show_unreadable(self):
        self.assertEqual(run("show", str(self.dir / "absent.toml"), "full").returncode, 2)


class ExclusiveTest(unittest.TestCase):
    """gate_clashes and HostLock (the exclusive checks)."""

    def setUp(self):
        sys.path.insert(0, str(HERE / "lib"))
        import levels
        self.levels = levels
        self.data = {"levels": {
            "regression": {"commands": ["python3 quick.py"]},
            "full": {"commands": ["python3  timed.py  --all", "make bench"], "exclusive": True}}}

    def clashes(self, gate):
        return self.levels.gate_clashes(self.data, {"s1": gate})

    def test_whole_command_in_a_chain_clashes(self):
        for gate in ("python3 timed.py --all", "test -f a && python3 timed.py --all", "python3 timed.py --all; true",
                     "x | make bench || y", "a &&\n  make bench"):
            self.assertEqual(len(self.clashes(gate)), 1, gate)
        self.assertEqual(self.clashes("make bench")[0], ("s1", "make bench", "full"))

    def test_other_commands_do_not_clash(self):
        for gate in ("python3 timed.py", "python3 timed.py --all --extra", "echo make bench", "python3 quick.py",
                     "xmake bench", ""):
            self.assertEqual(self.clashes(gate), [], gate)

    def test_a_level_that_is_not_exclusive_never_clashes(self):
        self.data["levels"]["full"]["exclusive"] = False
        self.assertEqual(self.clashes("make bench"), [])

    def test_host_lock_has_one_holder_and_frees_on_exit(self):
        import tempfile
        import threading
        with tempfile.TemporaryDirectory() as tmp:
            order = []
            first = self.levels.HostLock(tmp, poll=0.02)
            with first:
                second = self.levels.HostLock(tmp, poll=0.02)

                def other():
                    with second:
                        order.append("second")
                t = threading.Thread(target=other)
                t.start()
                time.sleep(0.3)
                order.append("first-done")
            t.join(5)
            self.assertEqual(order, ["first-done", "second"])
            self.assertGreaterEqual(second.wait_ms, 200)
            with self.levels.HostLock(tmp) as again:
                self.assertLess(again.wait_ms, 200)

    def test_runtime_root_is_two_levels_above_the_work_directory(self):
        self.assertEqual(self.levels.runtime_root("/a/b/repo/plan"), Path("/a/b"))


class GatesCommandTest(unittest.TestCase):
    """levels.py exclusive-gates reads the declaration and the steps at a commit."""

    def make(self, tmp, gate, status="pending"):
        repo = Path(tmp)
        (repo / "plans/p/steps").mkdir(parents=True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
        (repo / "test-levels.toml").write_text(VALID)
        (repo / "plans/p/steps/01-a.md").write_text(
            f"---\nid: 01-a\nstatus: {status}\ndepends_on: []\ntouches:\n  - a\nlane: none\ngate: {gate}\n---\n# a\n")
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e.x", GIT_COMMITTER_NAME="t",
                   GIT_COMMITTER_EMAIL="t@e.x")
        subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "x"], check=True, env=env)
        return repo

    def run_gates(self, repo):
        return subprocess.run([sys.executable, str(LEVELS), "exclusive-gates", str(repo), "HEAD", "p"],
                              capture_output=True, text=True)

    def test_clash_is_refused_and_named(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            r = self.run_gates(self.make(tmp, "python3 scripts/secret_guard.py --tracked && true"))
            self.assertEqual(r.returncode, 1, r.stdout)
            self.assertIn("step 01-a", r.stdout)
            self.assertIn("python3 scripts/secret_guard.py --tracked", r.stdout)
            self.assertIn("Move the command to a level", r.stdout)

    def test_controls(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.run_gates(self.make(tmp, "test -f a.out")).returncode, 0)
        with tempfile.TemporaryDirectory() as tmp:   # a step that is done has no gate to run
            self.assertEqual(self.run_gates(self.make(tmp, "python3 scripts/secret_guard.py --tracked", "done")).returncode, 0)
        with tempfile.TemporaryDirectory() as tmp:   # no declaration
            repo = self.make(tmp, "python3 scripts/secret_guard.py --tracked")
            subprocess.run(["git", "-C", str(repo), "rm", "-q", "test-levels.toml"], check=True)
            subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@e.x", "commit", "-q", "-m", "y"], check=True)
            self.assertEqual(self.run_gates(repo).returncode, 0)

    def test_bad_usage(self):
        r = subprocess.run([sys.executable, str(LEVELS), "exclusive-gates", "x"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()

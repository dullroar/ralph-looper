#!/usr/bin/env python3
"""Run me when: I changed lib/contracts.py, the contract mode or the acceptance block of lib/checkpoint.py, or the step
front matter that other repositories read (lib/pick_step.py).

Tests the owed and discharged contract checks (design: plans/archive/test-scheduling/design.md, "Cross-repository contracts")
with scratch producer and consumer repositories, and holds the expectations of the consumers of the contract
`step-front-matter`. No model, no network. Cases:

  expectations   the six required keys, and an unknown key (`test_level`) is accepted
  no match       a change that matches no rule writes no record
  producer check a failing producer check writes no record (exit 13)
  owed           a matched rule writes one owed record for each consumer; the same change twice writes no second one
  acceptance     blocked while a record is owed (exit 13, names contract, consumer and command); accepted after discharge
  run            a passing and a failing consumer, a consumer that is not there, a consumer on a dirty checkout
                 (the scratch worktree does not see the dirt), no REPOS_ROOT (exit 2), no change of any checkout
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "scripts"))
import pick_step  # noqa: E402
import check_plan  # noqa: E402

# The scratch repositories commit with this identity; a CI runner has no global git identity.
for _k, _v in (("GIT_AUTHOR_NAME", "t"), ("GIT_AUTHOR_EMAIL", "t@example.com"),
               ("GIT_COMMITTER_NAME", "t"), ("GIT_COMMITTER_EMAIL", "t@example.com")):
    os.environ.setdefault(_k, _v)

CONTRACTS = ROOT / "lib" / "contracts.py"
CHECKPOINT = ROOT / "lib" / "checkpoint.py"
GIT_ENV = dict(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")

# Fixture copy of the rule that the consumers of `step-front-matter` hold: the required keys of a step file.
# Source: scripts/check_plan.py (REQUIRED, and "missing" is the only key check), commit
# 3b5545126eb4f1a8670bdb208d27c1c4009acbe8 of this repository. The consumer repositories (repo-template,
# deterministic-controls) copy this script. Their own commits were not reachable when this fixture was written.
CONSUMER_REQUIRED = ("id", "status", "depends_on", "touches", "lane", "gate")

STEP = """---
id: 01-a
status: pending
depends_on: []
touches:
  - a.txt
lane: none
gate: test -f a.txt
{extra}---
# step
"""


def consumer_missing(meta: dict) -> list:
    """The consumer rule: a step file is valid if each required key is there. Other keys are not looked at."""
    return [k for k in CONSUMER_REQUIRED if k not in meta]


def git(cwd, *args):
    proc = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True,
                          env=dict(os.environ, **GIT_ENV))
    return proc.stdout.strip()


class FrontMatterContract(unittest.TestCase):
    def test_six_required_keys(self):
        meta = pick_step.parse(STEP.format(extra=""))
        self.assertEqual(consumer_missing(meta), [])
        for key in CONSUMER_REQUIRED:
            self.assertEqual(consumer_missing({k: v for k, v in meta.items() if k != key}), [key])

    def test_unknown_key_is_accepted(self):
        meta = pick_step.parse(STEP.format(extra="test_level: regression\nsome_future_key: x\n"))
        self.assertEqual(meta.get("test_level"), "regression")
        self.assertEqual(consumer_missing(meta), [])

    def test_check_plan_accepts_test_level(self):
        with tempfile.TemporaryDirectory() as tmp:
            plan = Path(tmp) / "plans" / "demo"
            (plan / "steps").mkdir(parents=True)
            (plan / "goal.md").write_text("# goal\n")
            (plan / "plan.md").write_text("# plan\n")
            (plan / "steps" / "01-a.md").write_text(STEP.format(extra="test_level: full\n"))
            self.assertEqual(check_plan.check_plan(plan, Path(tmp)), [])


PRODUCER_DECL = """schema_version = 1

[levels.full]
commands = ["true"]
timeout_minutes = 2

[[contract]]
name = "shape"
paths = ["lib/shared.py"]
check = '{check}'
consumers = ["cons-ok", "cons-bad", "cons-gone"]
"""

CONSUMER_DECL = """schema_version = 1

[levels.full]
commands = ["true"]
timeout_minutes = 2

[[contract]]
name = "shape"
paths = ["lib/shared.py"]
check = '{check}'
consumers = ["producer"]
"""

GOOD = 'grep -q good "$CONTRACT_PRODUCER/lib/shared.py" && test ! -e DIRT'
BAD = 'grep -q never "$CONTRACT_PRODUCER/lib/shared.py"'


class Scratch(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.repos, self.ralph = self.tmp / "repos", self.tmp / "ralph"
        self.repos.mkdir()
        self.producer = self.repos / "producer"
        self.work = self.ralph / "producer" / "plan"
        self.make_repo(self.producer, {"lib/shared.py": "v1\n", "README.md": "r\n",
                                       "test-levels.toml": PRODUCER_DECL.format(check="true")})
        self.base = git(self.producer, "rev-parse", "HEAD")

    def make_repo(self, path, files):
        path.mkdir(parents=True, exist_ok=True)
        git(path, "init", "-q", "-b", "main")
        self.commit(path, files, "base")

    def commit(self, path, files, message):
        for name, text in files.items():
            (path / name).parent.mkdir(parents=True, exist_ok=True)
            (path / name).write_text(text)
        git(path, "add", "-A")
        git(path, "commit", "-q", "-m", message)
        return git(path, "rev-parse", "HEAD")

    def make_consumers(self):
        self.make_repo(self.repos / "cons-ok", {"test-levels.toml": CONSUMER_DECL.format(check=GOOD)})
        self.make_repo(self.repos / "cons-bad", {"test-levels.toml": CONSUMER_DECL.format(check=BAD)})

    def run_tool(self, tool, *args, env=True):
        environ = {k: v for k, v in os.environ.items() if k not in ("REPOS_ROOT", "RALPH_WORK")}
        if env:
            environ.update(REPOS_ROOT=str(self.repos), RALPH_WORK=str(self.ralph))
        proc = subprocess.run([sys.executable, "-I", str(tool), *map(str, args)], capture_output=True, text=True,
                              env=environ, timeout=120)
        return proc.returncode, proc.stdout + proc.stderr

    def contracts(self, mode, *args, **kw):
        return self.run_tool(CONTRACTS, mode, self.producer, "plan", self.work, *args, **kw)

    def checkpoint(self, mode, head, *args):
        return self.run_tool(CHECKPOINT, mode, self.producer, "plan", self.work, head, *args)

    def records(self, kind):
        path = self.work / "evidence.jsonl"
        if not path.exists():
            return []
        rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        return [r for r in rows if r.get("kind") == kind]

    def change_shared(self, text="good\n"):
        return self.commit(self.producer, {"lib/shared.py": text}, "change the shared file")

    def snapshot(self, name):
        repo = self.repos / name
        return (git(repo, "rev-parse", "HEAD"), git(repo, "status", "--porcelain"), git(repo, "branch", "--list"))


class OwedTest(Scratch):
    def test_no_match_writes_nothing(self):
        head = self.commit(self.producer, {"README.md": "changed\n"}, "docs")
        code, out = self.checkpoint("contract", head, "--base", self.base)
        self.assertEqual((code, out), (0, ""))
        code, out = self.contracts("owed", head, "--base", self.base)
        self.assertEqual(code, 0, out)
        self.assertIn("owed: none", out)
        self.assertEqual(self.records("owed"), [])

    def test_failed_producer_check_writes_nothing(self):
        self.commit(self.producer, {"test-levels.toml": PRODUCER_DECL.format(check="false")}, "strict check")
        base = git(self.producer, "rev-parse", "HEAD")
        head = self.change_shared()
        code, out = self.checkpoint("contract", head, "--base", base)
        self.assertEqual(code, 13, out)
        self.assertIn("CONTRACT CHECK FAILED: shape", out)
        self.assertEqual(self.records("owed"), [])

    def test_owed_record_for_each_consumer_once(self):
        head = self.change_shared()
        code, out = self.checkpoint("contract", head, "--base", self.base)
        self.assertEqual(code, 0, out)
        self.assertIn("CONTRACT CHECK PASSED: shape", out)
        owed = self.records("owed")
        self.assertEqual(sorted(r["consumer"] for r in owed), ["cons-bad", "cons-gone", "cons-ok"])
        self.assertTrue(all(r["tree"] == git(self.producer, "rev-parse", f"{head}^{{tree}}") for r in owed))
        self.checkpoint("contract", head, "--base", self.base)
        self.assertEqual(len(self.records("owed")), 3)


class DischargeTest(Scratch):
    def setUp(self):
        super().setUp()
        self.make_consumers()
        (self.repos / "cons-ok" / "DIRT").write_text("untracked\n")   # the scratch worktree must not see this
        (self.repos / "cons-ok" / "test-levels.toml").write_text("dirty and broken\n")   # nor this
        self.head = self.change_shared()
        code, out = self.checkpoint("contract", self.head, "--base", self.base)
        self.assertEqual(code, 0, out)
        self.before = {n: self.snapshot(n) for n in ("cons-ok", "cons-bad")}

    def test_acceptance_blocked_then_accepted(self):
        code, out = self.checkpoint("acceptance", self.head)
        self.assertEqual(code, 13, out)
        for part in ("ACCEPTANCE BLOCKED", "contract shape", "consumer cons-ok", "python3 lib/contracts.py run"):
            self.assertIn(part, out)
        code, out = self.contracts("run")
        self.assertEqual(code, 13, out)
        self.assertIn("DISCHARGED: contract shape, consumer cons-ok", out)
        self.assertIn("OWED: contract shape, consumer cons-bad: the consumer check result is fail", out)
        self.assertIn("OWED: contract shape, consumer cons-gone: the consumer is not under REPOS_ROOT", out)
        self.assertIn("1 discharged, 2 still owed", out)
        code, out = self.checkpoint("acceptance", self.head)
        self.assertEqual(code, 13, out)
        self.assertNotIn("consumer cons-ok", out)
        code, out = self.contracts("status")
        self.assertEqual(code, 13, out)
        self.assertIn("discharged: contract shape, consumer cons-ok", out)

        # The consumers fix their checks and the missing one is cloned. The next run discharges the rest.
        self.commit(self.repos / "cons-bad", {"test-levels.toml": CONSUMER_DECL.format(check=GOOD)}, "fix")
        self.make_repo(self.repos / "cons-gone", {"test-levels.toml": CONSUMER_DECL.format(check=GOOD)})
        code, out = self.contracts("run")
        self.assertEqual(code, 0, out)
        self.assertIn("2 discharged, 0 still owed", out)
        code, out = self.checkpoint("acceptance", self.head)
        self.assertEqual(code, 0, out)
        self.assertIn("ACCEPTED", out)
        code, out = self.contracts("status")
        self.assertEqual((code, "nothing is owed" in out), (0, True), out)

    def test_dirty_checkout_is_not_seen_and_nothing_changes(self):
        code, out = self.contracts("run")
        self.assertIn("DISCHARGED: contract shape, consumer cons-ok", out)
        self.assertEqual(self.before, {n: self.snapshot(n) for n in ("cons-ok", "cons-bad")})
        self.assertTrue((self.repos / "cons-ok" / "DIRT").exists())
        self.assertEqual((self.repos / "cons-ok" / "test-levels.toml").read_text(), "dirty and broken\n")
        self.assertEqual(git(self.repos / "cons-ok", "worktree", "list").count("\n"), 0)   # no scratch worktree left

    def test_needs_both_roots(self):
        code, out = self.contracts("run", env=False)
        self.assertEqual(code, 2, out)
        self.assertIn("REPOS_ROOT and RALPH_WORK must be set", out)

    def test_consumer_without_a_check_stays_owed(self):
        self.commit(self.repos / "cons-bad", {"test-levels.toml": "schema_version = 1\n\n[levels.full]\n"
                                              'commands = ["true"]\n'}, "no rule")
        code, out = self.contracts("run")
        self.assertIn("OWED: contract shape, consumer cons-bad: cons-bad has no check for this contract", out)

    def test_a_later_change_is_owed_again(self):
        self.commit(self.repos / "cons-bad", {"test-levels.toml": CONSUMER_DECL.format(check=GOOD)}, "fix")
        self.make_repo(self.repos / "cons-gone", {"test-levels.toml": CONSUMER_DECL.format(check=GOOD)})
        self.assertEqual(self.contracts("run")[0], 0)
        head2 = self.change_shared("good again\n")
        self.checkpoint("contract", head2, "--base", self.head)
        code, out = self.checkpoint("acceptance", head2)
        self.assertEqual(code, 13, out)
        self.assertIn(head2[:12], out)


if __name__ == "__main__":
    unittest.main()

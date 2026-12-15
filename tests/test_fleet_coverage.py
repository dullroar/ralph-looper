#!/usr/bin/env python3
"""Test plans/archive/test-scheduling/fleet/check_coverage.py with synthetic inventories.

Run me when: you change the coverage checker or the shape of the operator data.
"""
import contextlib
import datetime
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

# The scratch repositories commit with this identity; a CI runner has no global git identity.
for _k, _v in (("GIT_AUTHOR_NAME", "t"), ("GIT_AUTHOR_EMAIL", "t@example.com"),
               ("GIT_COMMITTER_NAME", "t"), ("GIT_COMMITTER_EMAIL", "t@example.com")):
    os.environ.setdefault(_k, _v)

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("check_coverage", ROOT / "plans/archive/test-scheduling/fleet/check_coverage.py")
cc = importlib.util.module_from_spec(SPEC)
sys.modules["check_coverage"] = cc
SPEC.loader.exec_module(cc)

TODAY = datetime.date(2026, 12, 15)
H = "a" * 40
T = "b" * 40


def receipt(name):
    return {"repo": "owner/" + name, "pr": "https://example.invalid/owner/%s/pull/3" % name,
            "verified_head": H, "accepted_tree": T, "merge_commit": H, "merged_tree": T,
            "default_branch": "main", "checks": [{"n": "context", "s": "completed", "c": "success"}],
            "published_on": "2026-12-15T00:00:00Z"}


def inv(name, archived="no", day="2026-12-15"):
    return {"repo": name, "archived": archived, "visibility": "public", "refreshed_on": day}


def done(wave="w1"):
    return [(wave, {"status": "done", "exit_code": 0})]


def info(declaration="valid", parity=True, published=True, na=False):
    return {"published": published, "declaration": declaration, "parity": parity, "not_applicable": na}


def fake(table):
    return lambda repo, rec: table.get(repo, info())


class Fixture:
    """A complete synthetic set: one row for each result."""

    def __init__(self):
        self.inventory = [inv(n) for n in ("a", "b", "c", "d", "e", "f", "g", SELF_NAME)] + [inv("old", "yes")]
        self.decisions = {"deferred": {"repos": ["d"]}, "exempt": {"repos": ["e"]}}
        self.assignment = [{"repo": "a", "shape": "short-suite", "reason": "x"},
                           {"repo": "b", "shape": "no-exec", "reason": "x"},
                           {"repo": "c", "shape": "no-exec", "reason": "x"},
                           {"repo": "g", "shape": "deferred", "reason": "x"}]
        self.records = {"a": done(), "b": done(), "c": done(), "f": done()}
        self.receipts = {n: receipt(n) for n in ("a", "b", "c", "f")}
        self.table = {"a": info(), "b": info(parity=False), "c": info("absent", False, na=True),
                      "f": info("absent", False), SELF_NAME: info("absent", False)}

    def run(self, today=TODAY):
        return cc.evaluate(self.inventory, self.decisions, self.assignment, self.records, self.receipts,
                           fake(self.table), today)


SELF_NAME = cc.SELF_REPO


class Evaluate(unittest.TestCase):
    def test_complete(self):
        results, errors = Fixture().run()
        self.assertEqual(errors, [])
        got = {repo: result for repo, (result, _) in results.items()}
        self.assertEqual(got, {"a": "adopted", "b": "declaration only", "c": "not applicable", "d": "deferred",
                               "e": "exempt", "f": "outstanding", "g": "deferred", SELF_NAME: "outstanding",
                               "old": "excluded"})

    def test_self_adopted_when_on_default_branch(self):
        fx = Fixture()
        fx.table[SELF_NAME] = info()
        results, errors = fx.run()
        self.assertEqual(errors, [])
        self.assertEqual(results[SELF_NAME][0], "adopted")

    def test_missing_row(self):
        fx = Fixture()
        fx.inventory.append(inv("lost"))
        _, errors = fx.run()
        self.assertEqual(errors, ["lost: no row (no decision, assignment, record or receipt)"])

    def test_double_row(self):
        fx = Fixture()
        fx.assignment.append({"repo": "a", "shape": "short-suite", "reason": "x"})
        _, errors = fx.run()
        self.assertIn("a: two rows in the assignment", errors)
        fx = Fixture()
        fx.inventory.append(inv("b"))
        _, errors = fx.run()
        self.assertIn("b: two rows in the inventory", errors)
        fx = Fixture()
        fx.records["a"] = done("w1") + done("w2")
        _, errors = fx.run()
        self.assertIn("a: fan-out records in 2 waves", errors)

    def test_adopted_target_without_declaration(self):
        fx = Fixture()
        fx.table["a"] = info("absent", False)
        results, errors = fx.run()
        self.assertEqual(errors, [])
        self.assertEqual(results["a"][0], "outstanding")
        fx.table["a"] = info("invalid", True)
        _, errors = fx.run()
        self.assertEqual(errors, ["a: the declaration on the default branch does not validate"])

    def test_old_inventory(self):
        fx = Fixture()
        fx.inventory[0]["refreshed_on"] = "2026-11-01"
        _, errors = fx.run()
        self.assertEqual(len(errors), 1)
        self.assertIn("inventory is stale", errors[0])

    def test_missing_and_bad_receipt(self):
        fx = Fixture()
        del fx.receipts["a"]
        _, errors = fx.run()
        self.assertEqual(errors, ["a: missing receipt"])
        fx = Fixture()
        fx.receipts["a"]["checks"][0]["c"] = "failure"
        _, errors = fx.run()
        self.assertIn("a: a check did not complete with success", errors[0])
        fx = Fixture()
        fx.receipts["a"]["merged_tree"] = "c" * 40
        _, errors = fx.run()
        self.assertIn("merged tree differs", errors[0])

    def test_merge_not_on_default_branch(self):
        fx = Fixture()
        fx.table["a"] = info(published=False)
        _, errors = fx.run()
        self.assertEqual(errors, ["a: the merge of the receipt is not on the fetched default branch"])

    def test_archived_wins_over_exempt(self):
        fx = Fixture()
        fx.inventory.append(inv("e2", "yes"))
        fx.decisions["exempt"]["repos"].append("e2")
        results, errors = fx.run()
        self.assertEqual(errors, [])
        self.assertEqual(results["e2"][0], "excluded")

    def test_row_outside_inventory(self):
        fx = Fixture()
        fx.assignment.append({"repo": "stray", "shape": "no-exec", "reason": "x"})
        _, errors = fx.run()
        self.assertEqual(errors, ["stray: a row outside the inventory"])


def git(path, *args):
    subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"})


class EndToEnd(unittest.TestCase):
    """The real reader on a tiny clone, through main()."""

    def build(self, tmp, declaration):
        work, repos = Path(tmp) / "work", Path(tmp) / "repos"
        (work / "ralph-looper" / "test-scheduling" / "operator" / "receipts").mkdir(parents=True)
        repo = repos / "child"
        repo.mkdir(parents=True)
        git(repo, "init", "-q", "-b", "main")
        if declaration:
            (repo / "test-levels.toml").write_text(
                'schema_version = 1\n[levels.full]\ncommands = ["python3 -V"]\ntimeout_minutes = 10\n', encoding="utf-8")
            (repo / "tests").mkdir()
            (repo / "tests" / "test_levels_parity.py").write_text("\n", encoding="utf-8")
        else:
            (repo / "README.md").write_text("x\n", encoding="utf-8")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "x")
        git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        sha = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        tree = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD^{tree}"], capture_output=True, text=True).stdout.strip()
        op = work / "ralph-looper" / "test-scheduling" / "operator"
        (op / "owner-inventory.tsv").write_text("repo\tarchived\tvisibility\trefreshed_on\nchild\tno\tpublic\t2026-12-15\n", encoding="utf-8")
        (op / "assignment.tsv").write_text("repo\tshape\treason\nchild\tshort-suite\tx\n", encoding="utf-8")
        (op / "owner-decisions.json").write_text("{}", encoding="utf-8")
        rec = receipt("child")
        rec.update(verified_head=sha, merge_commit=sha, accepted_tree=tree, merged_tree=tree)
        (op / "receipts" / "child.json").write_text(json.dumps(rec), encoding="utf-8")
        target = work / "fanout" / "test-scheduling" / "w1" / "targets"
        target.mkdir(parents=True)
        (target / "child.json").write_text(json.dumps({"status": "done", "exit_code": 0}), encoding="utf-8")
        return work, repos

    def main(self, work, repos):
        argv = ["--work", str(work / "ralph-looper" / "test-scheduling"), "--repos", str(repos),
                "--today", "2026-12-15"]
        out, err = io.StringIO(), io.StringIO()
        old = os.environ.get("RALPH_WORK")
        os.environ["RALPH_WORK"] = str(work)
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = cc.main(argv)
        finally:
            if old is None:
                del os.environ["RALPH_WORK"]
            else:
                os.environ["RALPH_WORK"] = old
        return code, out.getvalue(), err.getvalue()

    def test_adopted(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out, err = self.main(*self.build(tmp, True))
        self.assertEqual((code, err), (0, ""), out)
        self.assertIn("adopted          1", out)
        self.assertNotIn("child", out)  # counts only

    def test_no_declaration(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out, err = self.main(*self.build(tmp, False))
        self.assertEqual(code, 0, err)
        self.assertIn("outstanding      1", out)

    def test_wrong_tree_is_not_published(self):
        with tempfile.TemporaryDirectory() as tmp:
            work, repos = self.build(tmp, True)
            path = work / "ralph-looper" / "test-scheduling" / "operator" / "receipts" / "child.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data.update(accepted_tree="d" * 40, merged_tree="d" * 40)
            path.write_text(json.dumps(data), encoding="utf-8")
            code, _, err = self.main(work, repos)
        self.assertEqual(code, 1)
        self.assertIn("not on the fetched default branch", err)


if __name__ == "__main__":
    unittest.main()

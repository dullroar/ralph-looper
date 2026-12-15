#!/usr/bin/env python3
"""Run me when: I changed lib/evidence.py.
Tests evidence records, the tree value and the freshness verdict in scratch repositories.
Needs only python3 and git. Each stale case has a clean control that is fresh."""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

# The scratch repositories commit with this identity; a CI runner has no global git identity.
for _k, _v in (("GIT_AUTHOR_NAME", "t"), ("GIT_AUTHOR_EMAIL", "t@example.com"),
               ("GIT_COMMITTER_NAME", "t"), ("GIT_COMMITTER_EMAIL", "t@example.com")):
    os.environ.setdefault(_k, _v)

HERE = pathlib.Path(__file__).resolve().parent.parent
TOOL = HERE / "lib" / "evidence.py"

DECL = """schema_version = 1

[levels.full]
commands = ["python3 -m unittest discover -s tests"]
timeout_minutes = 5
"""


def run(*args, stdin=None):
    proc = subprocess.run([sys.executable, "-I", str(TOOL), *map(str, args)],
                          capture_output=True, text=True, input=stdin, check=False)
    return proc.returncode, proc.stdout, proc.stderr


def git(cwd, *args):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")
    proc = subprocess.run(["git", *map(str, args)], cwd=cwd, capture_output=True, text=True,
                          env=env, check=True)
    return proc.stdout.strip()


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = pathlib.Path(self._tmp.name)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        self.work = self.tmp / "work"
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / ".gitignore").write_text("ignored.txt\n")
        (self.repo / "a.txt").write_text("one\n")
        (self.repo / "test-levels.toml").write_text(DECL)
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "init")

    def ledger(self):
        return self.work / "evidence.jsonl"


class TreeTests(Base):
    def test_equals_commit_tree_when_clean(self):
        code, out, err = run("tree", self.repo)
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), git(self.repo, "rev-parse", "HEAD^{tree}"))

    def test_same_before_and_after_commit(self):
        (self.repo / "b.txt").write_text("new\n")
        (self.repo / "a.txt").write_text("changed\n")
        before = run("tree", self.repo)[1].strip()
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "work")
        after = run("tree", self.repo)[1].strip()
        self.assertEqual(before, after)
        self.assertEqual(after, git(self.repo, "rev-parse", "HEAD^{tree}"))

    def test_leaves_status_and_index_unchanged(self):
        (self.repo / "b.txt").write_text("new\n")
        (self.repo / "a.txt").write_text("changed\n")
        (self.repo / "ignored.txt").write_text("x\n")
        status = git(self.repo, "status", "--porcelain")
        staged = git(self.repo, "diff", "--cached", "--name-only")
        code, out, err = run("tree", self.repo)
        self.assertEqual(code, 0, err)
        self.assertEqual(git(self.repo, "status", "--porcelain"), status)
        self.assertEqual(git(self.repo, "diff", "--cached", "--name-only"), staged)
        self.assertEqual((self.repo / "b.txt").read_text(), "new\n")

    def test_ignored_file_does_not_change_tree_and_content_does(self):
        base = run("tree", self.repo)[1]
        (self.repo / "ignored.txt").write_text("x\n")
        self.assertEqual(run("tree", self.repo)[1], base)
        (self.repo / "a.txt").write_text("changed\n")
        self.assertNotEqual(run("tree", self.repo)[1], base)

    def test_deleted_tracked_file_changes_tree(self):
        base = run("tree", self.repo)[1]
        (self.repo / "a.txt").unlink()
        self.assertNotEqual(run("tree", self.repo)[1], base)


def good(**over):
    rec = {"plan": "p", "step": "s1", "kind": "acceptance", "level": "full",
           "commit": "abc", "tree": "T1", "exact": True,
           "command_digest": "C1", "declaration_digest": "D1",
           "commands": [{"exit": 0, "ms": 5, "timeout": False}],
           "result": "pass", "ids": {"passed": 10, "failed": 0, "skipped": 0, "duplicate": 0}}
    rec.update(over)
    return rec


class RecordTests(Base):
    def put(self, rec):
        return run("record", self.work, stdin=json.dumps(rec))

    def verdict(self, **over):
        want = {"tree": "T1", "level": "full", "command-digest": "C1", "declaration-digest": "D1"}
        want.update(over)
        args = ["verdict", self.work]
        for k, v in want.items():
            args += [f"--{k}", v]
        code, out, err = run(*args)
        self.assertIn(code, (0, 1), err)
        return out.split(":")[0], out

    def test_write_and_read_back(self):
        code, _, err = self.put(good())
        self.assertEqual(code, 0, err)
        lines = self.ledger().read_text().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(json.loads(lines[0])["schema"], 1)

    def test_refuse_missing_required_fields(self):
        for key in ("tree", "level", "result", "command_digest"):
            rec = good()
            del rec[key]
            code, _, err = self.put(rec)
            self.assertEqual(code, 2, key)
            self.assertIn(key, err)
        self.assertFalse(self.ledger().exists())
        self.assertEqual(self.put(good())[0], 0)  # control

    def test_refuse_log_prompt_and_outside_paths(self):
        for extra in ({"log": "text"}, {"prompt": "do it"}, {"note": "/etc/passwd"},
                      {"note": "../x"}, {"note": "C:\\Users\\x"}, {"commands": [{"stdout": "x"}]}):
            code, _, _ = self.put(good(**extra))
            self.assertEqual(code, 2, extra)
        self.assertFalse(self.ledger().exists())
        self.assertEqual(self.put(good(note="lib/evidence.py"))[0], 0)  # control

    def test_refuse_unknown_level_and_result(self):
        self.assertEqual(self.put(good(level="nope"))[0], 2)
        self.assertEqual(self.put(good(result="maybe"))[0], 2)

    def test_partial_last_line_gets_new_line(self):
        self.work.mkdir()
        self.ledger().write_text('{"schema": 1, "tree": "par')
        self.assertEqual(self.put(good())[0], 0)
        lines = self.ledger().read_text().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(json.loads(lines[1])["tree"], "T1")
        self.assertEqual(self.verdict()[0], "fresh")

    def test_empty_and_missing_file(self):
        self.assertEqual(self.verdict()[0], "missing")
        self.work.mkdir()
        self.ledger().write_text("")
        self.assertEqual(self.verdict()[0], "missing")
        self.assertEqual(self.put(good())[0], 0)
        self.assertEqual(self.ledger().read_text().count("\n"), 1)

    def test_older_schema_is_ignored(self):
        self.work.mkdir()
        old = dict(good(), schema=0)
        self.ledger().write_text(json.dumps(old) + "\n")
        self.assertEqual(self.verdict()[0], "missing")
        self.put(good())
        self.assertEqual(self.verdict()[0], "fresh")

    def test_two_writers_at_the_same_time(self):
        self.work.mkdir()
        procs = []
        for n in range(8):
            rec = good(step=f"s{n}", note="x" * 20000)
            procs.append(subprocess.Popen(
                [sys.executable, "-I", str(TOOL), "record", str(self.work)],
                stdin=subprocess.PIPE, text=True))
            procs[-1].stdin.write(json.dumps(rec))
            procs[-1].stdin.close()
        for p in procs:
            self.assertEqual(p.wait(), 0)
        lines = self.ledger().read_text().splitlines()
        self.assertEqual(len(lines), 8)
        self.assertEqual(sorted(json.loads(x)["step"] for x in lines), sorted(f"s{n}" for n in range(8)))

    # Criterion 3: each change gives stale or missing; the control gives fresh.
    def test_clean_control_is_fresh(self):
        self.put(good())
        self.assertEqual(self.verdict()[0], "fresh")

    def test_changes_are_stale(self):
        cases = {
            "tree": ({}, {"tree": "T2"}),
            "command": ({}, {"command-digest": "C2"}),
            "declaration": ({}, {"declaration-digest": "D2"}),
            "level": ({}, {"level": "regression"}),
            "result fail": ({"result": "fail"}, {}),
            "result timeout": ({"result": "timeout"}, {}),
            "command timeout": ({"commands": [{"exit": 0, "ms": 5, "timeout": True}]}, {}),
            "not exact": ({"exact": False}, {}),
        }
        self.assertEqual(len(cases), 8)
        for name, (rec_over, want_over) in cases.items():
            with self.subTest(name):
                if self.work.exists():
                    self.ledger().unlink(missing_ok=True)
                self.put(good(**rec_over))
                self.assertIn(self.verdict(**want_over)[0], ("stale", "missing"))
                self.assertEqual(self.verdict(**want_over)[0] == "fresh", False)

    def test_skip_where_earlier_ran_is_stale(self):
        self.put(good(tree="T0", ids={"passed": 10, "failed": 0, "skipped": 0, "duplicate": 0}))
        self.put(good(ids={"passed": 9, "failed": 0, "skipped": 1, "duplicate": 0}))
        verdict, out = self.verdict()
        # The first record is for another tree, so the candidate record is the skipping one.
        self.assertEqual(verdict, "stale", out)
        self.assertIn("skipped", out)
        # Control: the same skip count as the earlier record is not new.
        self.ledger().unlink()
        self.put(good(tree="T0", ids={"passed": 9, "failed": 0, "skipped": 1, "duplicate": 0}))
        self.put(good(ids={"passed": 9, "failed": 0, "skipped": 1, "duplicate": 0}))
        self.assertEqual(self.verdict()[0], "fresh")

    def test_owed_contract_is_stale_until_discharged(self):
        self.put(good())
        self.put(good(kind="owed", contract="c", consumer="x"))
        verdict, out = self.verdict()
        self.assertEqual(verdict, "stale")
        self.assertIn("contract", out)
        self.put(good(kind="discharged", contract="c", consumer="x"))
        self.assertEqual(self.verdict()[0], "fresh")

    def test_exit_code_of_verdict(self):
        self.put(good())
        args = ["verdict", self.work, "--tree", "T1", "--level", "full",
                "--command-digest", "C1", "--declaration-digest", "D1"]
        self.assertEqual(run(*args)[0], 0)
        args[3] = "T2"
        self.assertEqual(run(*args)[0], 1)


class StatusTests(Base):
    def digests(self):
        sys.path.insert(0, str(HERE / "lib"))
        import levels
        data = levels.load(self.repo / "test-levels.toml")
        import hashlib
        return (levels.commands_digest(data["levels"]["full"]),
                hashlib.sha256((self.repo / "test-levels.toml").read_bytes()).hexdigest())

    def test_missing_without_declaration(self):
        git(self.repo, "rm", "-q", "test-levels.toml")
        git(self.repo, "commit", "-q", "-m", "rm")
        code, out, _ = run("status", self.repo, "p", self.work)
        self.assertEqual(code, 1)
        self.assertIn("missing", out)

    def test_fresh_then_stale_after_commit(self):
        cmd, decl = self.digests()
        tree = git(self.repo, "rev-parse", "HEAD^{tree}")
        head = git(self.repo, "rev-parse", "HEAD")
        rec = good(tree=tree, commit=head, command_digest=cmd, declaration_digest=decl)
        self.assertEqual(run("record", self.work, stdin=json.dumps(rec))[0], 0)
        code, out, err = run("status", self.repo, "p", self.work)
        self.assertEqual(code, 0, err)
        self.assertIn("verdict fresh", out)
        self.assertIn("commits since it: 0", out)
        (self.repo / "a.txt").write_text("later\n")
        git(self.repo, "commit", "-q", "-am", "later")
        code, out, _ = run("status", self.repo, "p", self.work)
        self.assertEqual(code, 1)
        self.assertIn("verdict stale", out)
        self.assertIn("commits since it: 1", out)

    def test_status_is_read_only(self):
        before = git(self.repo, "status", "--porcelain")
        run("status", self.repo, "p", self.work)
        self.assertEqual(git(self.repo, "status", "--porcelain"), before)
        self.assertFalse(self.work.exists())


if __name__ == "__main__":
    unittest.main()

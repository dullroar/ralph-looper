#!/usr/bin/env python3
"""Tests for `lib/pick_step.py explain`. They run the CLI on scratch plans."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PICK = Path(__file__).resolve().parent.parent / "lib" / "pick_step.py"


class Base(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.root = self.tmp / "repo"
        self.plan = self.root / "plans" / "demo"
        (self.plan / "steps").mkdir(parents=True)
        self.runtime = self.tmp / "runtime"

    def step(self, sid: str, status: str = "pending", deps=(), touches=None, lane: str = "none",
             agent: str = "", extra: str = "") -> Path:
        touches = [f"src/{sid}.txt"] if touches is None else touches
        lines = ["---", f"id: {sid}", f"status: {status}", f"depends_on: [{', '.join(deps)}]", "touches:"]
        lines += [f'  - "{t}"' for t in touches]
        lines += [f"lane: {lane}"]
        if agent:
            lines += [f"agent: {agent}"]
        if extra:
            lines += [extra]
        path = self.plan / "steps" / f"{sid}.md"
        path.write_text("\n".join(lines + ["---", "", f"# {sid}", ""]), encoding="utf-8")
        return path

    def cli(self, *args: str) -> subprocess.CompletedProcess:
        env = dict(os.environ, RALPH_WORK=str(self.runtime), HOME=str(self.tmp / "home"))
        return subprocess.run([sys.executable, "-I", str(PICK), *args], capture_output=True, text=True,
                              env=env, cwd=self.tmp)

    def explain(self, jobs: int, active: str = "", skip: str = "") -> dict:
        """Run `explain` and check that it agrees with `ready` for the same arguments."""
        args = [str(self.plan), "--max", str(jobs), "--active", active, "--skip", skip]
        proc = self.cli("explain", *args)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        ready = self.cli("ready", *args)
        self.assertEqual(ready.returncode, 0, ready.stderr)
        picked = [json.loads(line)["id"] for line in ready.stdout.splitlines()]
        self.assertEqual(report["selected"], picked)
        self.assertEqual([r["id"] for r in report["steps"] if r["reason"] == "selected"], picked)
        return report

    @staticmethod
    def rows(report: dict) -> dict:
        return {r["id"]: r for r in report["steps"]}

    def reasons(self, report: dict) -> dict:
        return {r["id"]: r["reason"] for r in report["steps"]}


class Selection(Base):
    def test_job_counts_match_ready(self) -> None:
        for sid in ("01-a", "02-b", "03-c"):
            self.step(sid)
        one = self.explain(1)
        self.assertEqual(one["selected"], ["01-a"])
        self.assertEqual(self.reasons(one), {"01-a": "selected", "02-b": "capacity_reached",
                                             "03-c": "capacity_reached"})
        self.assertEqual(self.explain(2)["selected"], ["01-a", "02-b"])
        self.assertEqual(self.explain(9)["selected"], ["01-a", "02-b", "03-c"])
        self.assertEqual([r["id"] for r in one["steps"]], ["01-a", "02-b", "03-c"])
        self.assertIn("declared constraints only", one["model"])

    def test_active_steps_use_slots(self) -> None:
        self.step("01-a", status="in_progress")
        self.step("02-b")
        self.step("03-c")
        two = self.explain(2, active="01-a")
        self.assertEqual(self.reasons(two), {"01-a": "already_active", "02-b": "selected",
                                             "03-c": "capacity_reached"})
        self.assertEqual(self.explain(1, active="01-a")["selected"], [])
        ghost = self.explain(2, active="09-gone", skip="08-gone")
        self.assertEqual(ghost["selected"], ["02-b"])
        self.assertEqual(ghost["unknown_active"], ["09-gone"])
        self.assertEqual(ghost["unknown_skip"], ["08-gone"])

    def test_two_glob_patterns_overlap(self) -> None:
        self.step("01-a", touches=["docs/*.md"])
        self.step("02-b", touches=["docs/guide-?.md"])
        report = self.explain(5)
        row = self.rows(report)["02-b"]
        self.assertEqual(row["reason"], "overlapping_path")
        self.assertEqual(row["blockers"], [{"step": "01-a", "kind": "path",
                                            "paths": ["docs/guide-?.md", "docs/*.md"]}])
        active = self.rows(self.explain(5, active="01-a"))["02-b"]
        self.assertEqual(active["blockers"][0]["step"], "01-a")

    def test_equal_lane_pair(self) -> None:
        self.step("01-a", lane="tests")
        self.step("02-b", lane="tests")
        row = self.rows(self.explain(5))["02-b"]
        self.assertEqual(row["reason"], "shared_lane")
        self.assertEqual(row["blockers"], [{"step": "01-a", "kind": "lane", "lane": "tests"}])
        # A clash is the reason also when no slot is free: more slots would not help.
        self.assertEqual(self.rows(self.explain(1))["02-b"]["reason"], "shared_lane")

    def test_path_and_lane_are_both_named(self) -> None:
        self.step("01-a", touches=["src"], lane="build")
        self.step("02-b", touches=["src/x.py"], lane="build")
        row = self.rows(self.explain(2))["02-b"]
        self.assertEqual(row["reason"], "overlapping_path")
        self.assertEqual([b["kind"] for b in row["blockers"]], ["path", "lane"])

    def test_waiting_operator(self) -> None:
        self.step("01-op", agent="operator")
        self.step("02-after", deps=["01-op"])
        self.step("03-free")
        first = self.rows(self.explain(1))["01-op"]
        self.assertEqual((first["reason"], first["agent"]), ("selected", "operator"))
        report = self.explain(2, skip="01-op")
        self.assertEqual(self.reasons(report), {"01-op": "skipped", "02-after": "dependency_pending",
                                                "03-free": "selected"})

    def test_dependencies_in_a_later_wave(self) -> None:
        first = self.step("01-a")
        self.step("02-b", deps=["01-a", "07-missing"])
        self.step("03-c", deps=["01-a"])
        report = self.explain(3)
        self.assertEqual(report["selected"], ["01-a"])
        self.assertEqual(self.rows(report)["02-b"]["waiting_on"],
                         [{"step": "01-a", "status": "pending"}, {"step": "07-missing", "status": None}])
        first.write_text(first.read_text(encoding="utf-8").replace("status: pending", "status: done"),
                         encoding="utf-8")
        later = self.explain(3)
        self.assertEqual(later["selected"], ["03-c"])
        self.assertEqual(self.rows(later)["01-a"]["reason"], "status_ineligible")
        self.assertEqual(self.rows(later)["01-a"]["status"], "done")

    def test_steps_added_between_calls(self) -> None:
        self.step("02-b")
        self.assertEqual(self.explain(1)["selected"], ["02-b"])
        self.step("01-a")
        self.assertEqual(self.explain(1)["selected"], ["01-a"])

    def test_ineligible_status_and_template(self) -> None:
        self.step("00-template")
        self.step("01-blocked", status="blocked")
        self.step("02-running", status="in_progress")
        self.assertEqual(self.reasons(self.explain(4)), {
            "00-template": "template", "01-blocked": "status_ineligible", "02-running": "status_ineligible"})


class Errors(Base):
    def test_bad_path(self) -> None:
        for path in (self.tmp / "absent", self.root, PICK):
            proc = self.cli("explain", str(path), "--max", "1")
            self.assertEqual((proc.returncode, proc.stdout), (2, ""), path)
            self.assertIn("not a plan directory", proc.stderr)

    def test_unreadable_step(self) -> None:
        (self.plan / "steps" / "01-a.md").write_bytes(b"---\nstatus: \xff\n---\n")
        proc = self.cli("explain", str(self.plan), "--max", "1")
        self.assertEqual((proc.returncode, proc.stdout), (2, ""))
        self.assertNotIn("Traceback", proc.stderr)

    def test_invalid_job_count_and_options(self) -> None:
        self.step("01-a")
        cases = ([], ["--max"], ["--max", "0"], ["--max", "-1"], ["--max", "two"], ["--max", "1.5"],
                 ["--max", "1", "--max", "2"], ["--max", "1", "--active"], ["--max", "1", "--jobs", "2"])
        for args in cases:
            proc = self.cli("explain", str(self.plan), *args)
            self.assertEqual((proc.returncode, proc.stdout), (2, ""), args)
            self.assertNotIn("Traceback", proc.stderr)

    def test_ready_behavior_is_kept(self) -> None:
        self.step("01-a")
        self.step("02-b")
        absent = self.cli("ready", str(self.tmp / "absent"), "--max", "1")
        self.assertEqual((absent.returncode, absent.stdout), (0, ""))
        unlimited = self.cli("ready", str(self.plan), "--max", "0")
        self.assertEqual(len(unlimited.stdout.splitlines()), 2)
        default = self.cli("ready", str(self.plan))
        self.assertEqual(json.loads(default.stdout), {
            "id": "01-a", "file": str(self.plan / "steps" / "01-a.md"), "tier": "", "agent": "",
            "touches": ["src/01-a.txt"]})


class ReadOnly(Base):
    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(self.root), "-c", "user.name=test", "-c", "user.email=test@example.invalid",
             "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
            capture_output=True, text=True, check=True).stdout

    def snapshot(self) -> tuple:
        refs = self.git("for-each-ref")
        worktrees = self.git("worktree", "list", "--porcelain")
        files = {str(p.relative_to(self.tmp)): p.read_bytes() if p.is_file() else None
                 for p in sorted(self.tmp.rglob("*"))}
        return refs, worktrees, files

    def test_nothing_changes_and_nothing_runs(self) -> None:
        marker = self.tmp / "marker"
        self.step("01-a", extra=f"gate: touch {marker}\nrun: touch {marker}")
        self.step("02-b", agent="script", extra=f"gate: touch {marker}\nrun: touch {marker}")
        checker = self.root / "scripts" / "plan_preflight.py"
        checker.parent.mkdir()
        checker.write_text(f"open({str(marker)!r}, 'w').close()\n", encoding="utf-8")
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "scratch")
        before = self.snapshot()
        proc = self.cli("explain", str(self.plan), "--max", "2")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(marker.exists())
        self.assertFalse(self.runtime.exists())
        checker_report = json.loads(proc.stdout)["checker"]
        self.assertTrue(checker_report["present"])
        self.assertEqual(checker_report["root"], str(self.root))
        self.assertEqual(checker_report["command"], "python3 scripts/plan_preflight.py plans/demo")

    def test_missing_checker_is_an_adoption_gap(self) -> None:
        self.step("01-a")
        self.git("init", "-q")   # a repository of its own: a stray .git in a parent of the temporary folder must not win
        report = self.explain(1)
        self.assertEqual(report["selected"], ["01-a"])
        self.assertFalse(report["checker"]["present"])
        self.assertIn("Adoption gap", report["checker"]["note"])
        self.assertEqual(report["checker"]["command"], "python3 scripts/plan_preflight.py plans/demo")


if __name__ == "__main__":
    unittest.main()

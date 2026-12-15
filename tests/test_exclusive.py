#!/usr/bin/env python3
"""Test the exclusive checks: the host lock, the order after batch peers, the refusal before dispatch and the check times.

Run me when: I changed exclusive checks in ralph-looper, ralph-looper.ps1, lib/checkpoint.py or lib/levels.py.
Uses scratch Git repositories and the fake agent. Costs no tokens. Needs git, python3. The PowerShell driver is
tested too where `pwsh` is installed.

Each case has a clean control: the same scene with `exclusive = false` (or without the holder, or without the clash)
must show the opposite result, so a pass is not luck of timing.
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import test_fanout as tf  # noqa: E402

# The scratch repositories commit with this identity; a CI runner has no global git identity.
for _k, _v in (("GIT_AUTHOR_NAME", "t"), ("GIT_AUTHOR_EMAIL", "t@example.com"),
               ("GIT_COMMITTER_NAME", "t"), ("GIT_COMMITTER_EMAIL", "t@example.com")):
    os.environ.setdefault(_k, _v)

# A timed command. It marks itself active, looks for the active mark of another command, holds a moment
# so that the other can see it, and logs "<name> overlap|alone <start> <end>".
TIMED = """\
import os, sys, time
d, name = sys.argv[1:3]
mine = os.path.join(d, "active-" + name)
open(mine, "w").close()
start = time.time()
seen = False
while time.time() - start < 1.2 and not seen:
    seen = any(f.startswith("active-") and f != "active-" + name for f in os.listdir(d))
    time.sleep(0.05)
if seen:
    time.sleep(0.4)
end = time.time()
os.remove(mine)
with open(os.path.join(d, "timed.log"), "a") as f:
    f.write(f"{name} {'overlap' if seen else 'alone'} {start:.3f} {end:.3f}\\n")
"""

MARK = """\
import sys, time
with open(sys.argv[1], "a") as f:
    f.write(f"{sys.argv[2]} {time.time():.3f}\\n")
"""

HOLDER = """\
import sys, time
sys.path.insert(0, sys.argv[1])
import levels
lock = levels.HostLock(sys.argv[2]).__enter__()
print("held", flush=True)
time.sleep(120)
"""


def run(*cmd, cwd=None, env=None):
    return subprocess.run(list(cmd), cwd=cwd, env=env, capture_output=True, text=True, check=True).stdout.strip()


def step_text(sid, gate, touches=None):
    return (f"---\nid: {sid}\nstatus: pending\ndepends_on: []\ntouches:\n  - {touches or sid + '.out'}\n"
            f"lane: none\ngate: {gate}\nevidence: \"\"\n---\n\n# {sid}\n")


def git_done(repo):
    """True if the child plan branch has all steps done."""
    text = subprocess.run(["git", "-C", str(repo), "show", "plan/child:plans/child/steps/02-b.md"],
                          capture_output=True, text=True).stdout
    return "status: done" in text


class Drivers:
    """The command lines of the drivers that this host can run."""

    def __init__(self):
        self.all = [("bash", None)]
        if shutil.which("pwsh"):
            self.all.append(("pwsh", None))

    @staticmethod
    def cmd(kind, repo, plan, jobs=None, check=None):
        if kind == "bash":
            c = [str(ROOT / "ralph-looper"), "--repo", str(repo), "--plan", plan, "--agent", "claude"]
            if jobs:
                c += ["--jobs", str(jobs)]
            if check:
                c += ["--check", check]
            return c
        c = ["pwsh", "-NoProfile", "-File", str(ROOT / "ralph-looper.ps1"), "-Repo", str(repo), "-Plan", plan]
        if jobs:
            c += ["-Jobs", str(jobs)]
        if check:
            c += ["-Check", check]
        return c


DRIVERS = Drivers()


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="exclusive-test-")
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name).resolve()
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.shared = self.tmp / "shared"   # the marks and the log of the timed commands
        self.shared.mkdir()
        self.timed = self.tmp / "timed.py"
        self.timed.write_text(TIMED)
        self.mark = self.tmp / "mark.py"
        self.mark.write_text(MARK)
        self.env = dict(os.environ, RALPH_WORK=str(self.work), AGENT_CMD=f"bash {HERE / 'fake-agent.sh'}",
                        RALPH_AGENT="claude", FAKE_SLEEP="0", MAX_ATTEMPTS="1", SLEEP_SECS="0",
                        GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t",
                        GIT_COMMITTER_EMAIL="t@example.com")
        for key in [k for k in self.env if k.startswith("AGENT_CMD_")] + ["LOCAL_AGENT_CMD"]:
            self.env.pop(key, None)

    def target(self, name, steps, declaration, plan="p"):
        """A scratch repository with one plan. STEPS is {id: (gate, touches)}."""
        repo = self.tmp / "repos" / name
        (repo / "plans" / plan / "steps").mkdir(parents=True)
        run("git", "init", "-q", "-b", "main", cwd=repo)
        (repo / "plans" / plan / "goal.md").write_text("# goal\n")
        (repo / "plans" / plan / "plan.md").write_text('---\ngist: "Read me when: test"\n---\n# plan\n')
        for sid, (gate, touches) in steps.items():
            (repo / "plans" / plan / "steps" / f"{sid}.md").write_text(step_text(sid, gate, touches))
        if declaration:
            (repo / "test-levels.toml").write_text(declaration)
        run("git", "add", "-A", cwd=repo)
        run("git", "commit", "-q", "-m", "init", cwd=repo, env=self.env)
        return repo

    def timed_declaration(self, name, exclusive, rule=""):
        return (f'schema_version = 1\n[levels.full]\ncommands = ["python3 {self.timed} {self.shared} {name}"]\n'
                f"timeout_minutes = 5\nexclusive = {'true' if exclusive else 'false'}\n{rule}")

    def evidence(self, repo_name, plan="p", root=None):
        path = (root or self.work) / repo_name / plan / "evidence.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]

    def timed_log(self):
        rows = [line.split() for line in (self.shared / "timed.log").read_text().splitlines()]
        return [(n, kind, float(a), float(b)) for n, kind, a, b in rows]

    def assert_disjoint(self, rows, names):
        spans = sorted((a, b, n) for n, _, a, b in rows if n in names)
        for (a1, b1, n1), (a2, b2, n2) in zip(spans, spans[1:]):
            self.assertLessEqual(b1, a2 + 0.001, f"{n1} and {n2} overlap: {spans}")


class LockTest(Base):
    def two_drivers(self, kind, exclusive):
        repos = [self.target(n, {"01-a": ("true", None)}, self.timed_declaration(n, exclusive))
                 for n in ("alpha", "beta")]
        procs = [subprocess.Popen(DRIVERS.cmd(kind, r, "p", check="full"), env=self.env, text=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT) for r in repos]
        outs = [p.communicate(timeout=120)[0] for p in procs]
        for p, out in zip(procs, outs):
            self.assertEqual(p.returncode, 0, out)
        return outs

    def test_two_drivers_never_overlap_and_the_control_does(self):
        for kind, _ in DRIVERS.all:
            with self.subTest(driver=kind):
                shutil.rmtree(self.shared)
                self.shared.mkdir()
                outs = self.two_drivers(kind, exclusive=True)
                rows = self.timed_log()
                self.assertEqual(len(rows), 2, rows)
                self.assertEqual({r[1] for r in rows}, {"alone"}, rows)
                self.assert_disjoint(rows, {"alpha", "beta"})
                recs = [r for n in ("alpha", "beta") for r in self.evidence(n) if r["kind"] == "manual"]
                self.assertEqual(len(recs), 2)
                for rec in recs:
                    cond = rec["conditions"]
                    self.assertIs(cond["exclusive"], True)
                    self.assertIn("lock_wait_ms", cond)
                    self.assertIn("load1", cond)
                self.assertGreater(max(r["conditions"]["lock_wait_ms"] for r in recs), 500,
                                   "one driver must have waited for the other")
                # the planner measure: the duration of each command and the load
                self.assertTrue(any("check: command 1:" in o and "load average" in o for o in outs), outs)
                self.assertTrue((self.work / "exclusive.lock").exists())
                # control: a level that is not exclusive runs beside the other driver
                shutil.rmtree(self.shared)
                self.shared.mkdir()
                shutil.rmtree(self.tmp / "repos")
                shutil.rmtree(self.work)
                self.work.mkdir()
                self.two_drivers(kind, exclusive=False)
                rows = self.timed_log()
                self.assertIn("overlap", {r[1] for r in rows}, rows)
                for n in ("alpha", "beta"):
                    rec = [r for r in self.evidence(n) if r["kind"] == "manual"][0]
                    self.assertIs(rec["conditions"]["exclusive"], False)
                    self.assertNotIn("lock_wait_ms", rec["conditions"])
                shutil.rmtree(self.tmp / "repos")
                shutil.rmtree(self.work)
                self.work.mkdir()
                shutil.rmtree(self.shared)
                self.shared.mkdir()

    def test_killed_holder_frees_the_lock(self):
        for kind, _ in DRIVERS.all:
            with self.subTest(driver=kind):
                holder_file = self.tmp / "holder.py"
                holder_file.write_text(HOLDER)
                repo = self.target(f"solo-{kind}", {"01-a": ("true", None)}, self.timed_declaration("solo", True))
                holder = subprocess.Popen([sys.executable, str(holder_file), str(ROOT / "lib"), str(self.work)],
                                          stdout=subprocess.PIPE, text=True)
                try:
                    self.assertEqual(holder.stdout.readline().strip(), "held")
                    driver = subprocess.Popen(DRIVERS.cmd(kind, repo, "p", check="full"), env=self.env, text=True,
                                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                    # The bound below is 2 s; the wait leaves 2 s for the driver to start (pwsh is slow on a busy host).
                    time.sleep(4.0)
                    self.assertIsNone(driver.poll(), "control: the driver must wait while the holder is alive")
                    self.assertFalse((self.shared / "timed.log").exists())
                    holder.send_signal(signal.SIGKILL)
                    holder.wait()
                    out = driver.communicate(timeout=60)[0]
                    self.assertEqual(driver.returncode, 0, out)
                finally:
                    if holder.poll() is None:
                        holder.kill()
                    holder.stdout.close()
                rec = [r for r in self.evidence(f"solo-{kind}") if r["kind"] == "manual"][0]
                self.assertGreater(rec["conditions"]["lock_wait_ms"], 2000)
                (self.shared / "timed.log").unlink()


class OrderTest(Base):
    """An owed exclusive level runs after the other steps of the batch."""

    def scene(self, exclusive):
        log = self.shared / "marks.log"
        rule = '\n[[escalate]]\nreason = "timed"\npaths = ["x.out"]\nlevel = "full"\n'
        decl = (f'schema_version = 1\n[levels.full]\ncommands = ["python3 {self.mark} {log} check-start", '
                f'"python3 {self.mark} {log} check-end"]\ntimeout_minutes = 5\nexclusive = '
                f"{'true' if exclusive else 'false'}\n{rule}")
        return self.target("solo", {"x": ("test -f x.out", None),
                                    "y": (f"sleep 2 && python3 {self.mark} {log} y-gate-end && test -f y.out", None)},
                           decl), log

    def marks(self, log):
        found = {}
        for line in log.read_text().splitlines():
            key, value = line.split()
            found.setdefault(key, float(value))   # the first mark: the acceptance run marks again at the end
        return found

    def test_exclusive_check_waits_for_the_peer_and_the_control_does_not(self):
        for kind, _ in DRIVERS.all:
            for exclusive in (True, False):
                with self.subTest(driver=kind, exclusive=exclusive):
                    shutil.rmtree(self.tmp / "repos", ignore_errors=True)
                    shutil.rmtree(self.work)
                    self.work.mkdir()
                    shutil.rmtree(self.shared)
                    self.shared.mkdir()
                    repo, log = self.scene(exclusive)
                    p = subprocess.run(DRIVERS.cmd(kind, repo, "p", jobs=2), env=self.env, text=True,
                                       capture_output=True, timeout=180)
                    self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                    marks = self.marks(log)
                    if exclusive:
                        self.assertGreaterEqual(marks["check-start"], marks["y-gate-end"], marks)
                    else:
                        self.assertLess(marks["check-start"], marks["y-gate-end"], marks)
                    recs = [r for r in self.evidence("solo") if r["kind"] == "escalation" and r["step"] == "x"]
                    self.assertTrue(recs, "no escalation record")
                    cond = recs[0]["conditions"]
                    self.assertEqual(cond["peers"], ["y"])
                    self.assertIs(cond["exclusive"], exclusive)
                    if exclusive:
                        self.assertIn("lock_wait_ms", cond)
                        self.assertGreater(cond["peer_wait_ms"], 500)
                        self.assertIn("load1", cond)


class RefusalTest(Base):
    def scene(self, gate_clash):
        log = self.shared / "marks.log"
        command = f"python3 {self.mark} {log} timed"
        decl = (f'schema_version = 1\n[levels.full]\ncommands = ["{command}", "echo second"]\ntimeout_minutes = 5\n'
                "exclusive = true\n")
        gate = f"{command} && test -f a.out" if gate_clash else "test -f a.out"
        return self.target("solo", {"a": (gate, None), "b": ("test -f b.out", None)}, decl), command

    def drive(self, kind, repo, jobs):
        shutil.rmtree(self.work)
        self.work.mkdir()
        fake_log = self.tmp / "agent.log"
        fake_log.unlink(missing_ok=True)
        env = dict(self.env, FAKE_LOG=str(fake_log))
        p = subprocess.run(DRIVERS.cmd(kind, repo, "p", jobs=jobs), env=env, text=True, capture_output=True, timeout=180)
        return p.returncode, p.stdout + p.stderr, fake_log.exists()

    def test_a_timed_command_in_a_gate_stops_a_parallel_run(self):
        for kind, _ in DRIVERS.all:
            with self.subTest(driver=kind):
                shutil.rmtree(self.tmp / "repos", ignore_errors=True)
                repo, command = self.scene(gate_clash=True)
                code, out, agent_ran = self.drive(kind, repo, jobs=2)
                self.assertEqual(code, 11, out)
                self.assertIn("step a", out)
                self.assertIn(command, out)
                self.assertIn("Move the command to a level", out)
                self.assertFalse(agent_ran, "no worker may start")
                # control 1: one job runs the same plan
                code, out, agent_ran = self.drive(kind, repo, jobs=1)
                self.assertEqual(code, 0, out)
                self.assertTrue(agent_ran)
                # control 2: two jobs, a gate without the command
                shutil.rmtree(self.tmp / "repos")
                repo, _ = self.scene(gate_clash=False)
                code, out, agent_ran = self.drive(kind, repo, jobs=2)
                self.assertEqual(code, 0, out)
                self.assertTrue(agent_ran)
                shutil.rmtree(self.tmp / "repos")


class FanoutTest(Base):
    """A wave of two children (lib/fanout.py run --jobs 2) shares one lock."""

    def run_wave(self, exclusive):
        case = tf.FanoutTest("test_run_limit_resume_and_verify")
        case.setUp()
        self.addCleanup(case.doCleanups)
        rule = '\n[[escalate]]\nreason = "timed"\npaths = ["*.out"]\nlevel = "full"\n'
        for name in ("alpha", "beta"):
            repo = case.repos / name
            (repo / "test-levels.toml").write_text(self.timed_declaration(name, exclusive, rule))
            tf.git(repo, "add", "-A")
            tf.git(repo, "commit", "-q", "-m", "levels")
            case.bases[name] = tf.git(repo, "rev-parse", "HEAD")
        case.seed_wave()
        # The exit code of fanout.py is not checked: its result check wants the old evidence text of a step
        # (no tree), so a finished child shows as `stopped` until the step 08-contracts changes fanout.py.
        code, out = case.fanout("run")
        for name in ("alpha", "beta"):
            self.assertEqual(case.record(name)["exit_code"], 0, out)
            self.assertTrue(git_done(case.repos / name), out)
        return case

    def test_two_children_never_overlap_and_the_control_does(self):
        case = self.run_wave(exclusive=True)
        rows = self.timed_log()
        self.assertGreaterEqual(len(rows), 4, rows)   # the owed check of each step and the acceptance run
        self.assertEqual({r[1] for r in rows}, {"alone"}, rows)
        self.assert_disjoint(rows, {"alpha", "beta"})
        self.assertEqual(len(list(case.work.rglob("exclusive.lock"))), 1)
        recs = [json.loads(line) for f in case.work.rglob("evidence.jsonl") for line in f.read_text().splitlines()
                if line.strip()]
        timed = [r for r in recs if r["kind"] in ("escalation", "acceptance")]
        self.assertTrue(timed and all(r["conditions"]["exclusive"] is True for r in timed))
        self.assertTrue(all("lock_wait_ms" in r["conditions"] for r in timed))
        # control
        shutil.rmtree(self.shared)
        self.shared.mkdir()
        self.run_wave(exclusive=False)
        self.assertIn("overlap", {r[1] for r in self.timed_log()}, self.timed_log())


if __name__ == "__main__":
    unittest.main()

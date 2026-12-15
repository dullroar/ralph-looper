#!/usr/bin/env python3
"""Replay a long plan offline: an interrupted worker, a scope amendment, an audit finding and a repair.

Run: python3 tests/test_long_run.py
Compares the runner at OLD_RUNNER with the runner of this checkout on equal inputs, in separate scratch
trees. Costs no tokens. Needs Linux, git (with OLD_RUNNER in the history), bash, flock, python3 and pwsh.
A missing pwsh or old revision is a failure, not a skip.
Set TEMPLATE_REPO to a clone of repo-template to use its pinned plan checker in the planner cases.
Without it, the planner cases use the stand-in of tests/test_target_preflight.py.
"""
from __future__ import annotations

import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "tests"))
from test_target_preflight import CHECKER as STAND_IN  # noqa: E402

OLD_RUNNER = "169789e"
TEMPLATE_PIN = "11adb408ed5b43cc79aca476c6a4cdb1eac663c9"
SHELLS = ("bash", "pwsh")

# One gate for each step. Each run adds one line to GATE_LOG.
GATES = r'''import os, sys
from pathlib import Path

name = sys.argv[1]
with open(os.environ["GATE_LOG"], "a") as log:
    log.write(name + "\n")

def lines(path):
    return Path(path).read_text().splitlines() if Path(path).is_file() else []

def routes():
    return [r.strip("/") for r in lines("api.txt") + lines("web.txt")]

def fail(text):
    sys.exit(f"{name}: {text}")

if name in ("api", "web"):
    lines(name + ".txt") or fail("no route")
elif name == "glossary":
    terms = dict(row.split(",", 1) for row in lines("terms.csv"))
    missing = [r for r in routes() if r not in terms]
    missing and fail(f"no term for {missing}")
    lines("glossary.md") == [f"- {k}: {v}" for k, v in terms.items()] or fail("glossary.md is not generated")
else:  # help (the repair) and close (the final audit)
    helped = [row.split(":")[0] for row in lines("help.md")]
    missing = [r for r in routes() if r not in helped]
    missing and fail(f"audit: no help for route {missing}")
    if name == "close":
        lines("report.md") == routes() or fail("report.md does not list the routes")
'''

# The fake worker. Argument: its identity. It acts only on the contract of its own worktree.
WORKER = r'''import json, os, re, subprocess, sys, time
from pathlib import Path

sys.stdin.read()
sid = os.environ["RALPH_STEP"]

def contract(text):
    return (re.findall(r"^(?:depends_on|gate):.*$", text, re.M), re.findall(r"^  - .*$", text, re.M))

mine = Path(f"plans/p/steps/{sid}.md").read_text()
plan = subprocess.run(["git", "show", f"refs/heads/plan/p:plans/p/steps/{sid}.md"],
                      capture_output=True, text=True, check=True).stdout
record = {"step": sid, "worker": sys.argv[1], "stale": contract(mine) != contract(plan), "reused": False}

def git(*args):
    subprocess.run(["git", *args], check=True)

def save(message):
    git("add", "-A")
    if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode:
        git("commit", "-q", "-m", message)

def log():
    with open(os.environ["WORKER_LOG"], "a") as out:
        out.write(json.dumps(record) + "\n")

if sid == "01-api":
    Path("api.txt").write_text("/users\n")
elif sid == "02-web":
    Path("web.txt").write_text("/home\n")
elif sid == "03-glossary":
    out = Path("glossary.md")
    saved = [l[len("proposed: "):] for l in out.read_text().splitlines()
             if l.startswith("proposed: ")] if out.is_file() else []
    rows = saved or ["users,People with an account", "home,The first page"]
    if "  - terms.csv" in mine:
        record["reused"] = bool(saved)
        Path("terms.csv").write_text("".join(r + "\n" for r in rows))
        out.write_text("".join("- {}: {}\n".format(*r.split(",", 1)) for r in rows))
    else:  # The source is outside the scope. Save the proposed rows and stop.
        out.write_text("".join(f"proposed: {r}\n" for r in rows))
        save("fake: proposed glossary rows")
        if os.environ.get("HANG_MARK"):
            log()
            Path(os.environ["HANG_MARK"]).write_text("saved\n")
            time.sleep(600)
elif sid == "03b-help":
    with open("help.md", "a") as out:
        out.write("home: The first page.\n")
elif sid == "04-close":
    routes = Path("api.txt").read_text() + Path("web.txt").read_text()
    Path("report.md").write_text(routes.replace("/", ""))
log()
save(f"fake: {sid}")
print('{"result":"done","total_cost_usd":0.01}')
'''


def clean_env() -> dict[str, str]:
    """An inherited override can start a real agent or change a limit."""
    drop = ("AGENT_CMD", "RALPH_", "GIT_", "MAX_")
    names = ("LOCAL_AGENT_CMD", "STEP_TIMEOUT_MIN", "GATE_TIMEOUT_MIN", "SLEEP_SECS", "HANG_MARK")
    env = {k: v for k, v in os.environ.items() if not k.startswith(drop) and k not in names}
    env.update(SLEEP_SECS="0", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")
    return env


def kill_session(leader: int) -> None:
    """kill -9 the driver and all its children. `timeout` makes new process groups, not new sessions."""
    for _ in range(20):
        found = False
        for stat in Path("/proc").glob("[0-9]*/stat"):
            try:
                fields = stat.read_text().rsplit(")", 1)[1].split()
                if int(fields[3]) == leader and fields[0] != "Z":
                    os.kill(int(stat.parent.name), signal.SIGKILL)
                    found = True
            except (OSError, ProcessLookupError):
                pass
        if not found:
            return
        time.sleep(0.05)


class Target:
    """One scratch target repository, its work directory and the launch counters."""

    def __init__(self, case: unittest.TestCase, runner: Path, shell: str) -> None:
        tmp = tempfile.TemporaryDirectory()
        case.addCleanup(tmp.cleanup)
        self.tmp, self.runner, self.shell = Path(tmp.name), runner, shell
        self.repo = self.tmp / "demo"
        self.work = self.tmp / "work/demo/p"
        self.plan_wt = self.work / "worktrees/_plan"
        self.worker_log = self.tmp / "workers.jsonl"
        self.gate_log = self.tmp / "gates"
        worker = self.tmp / "worker.py"
        worker.write_text(WORKER, encoding="utf-8")
        self.env = clean_env()
        self.env.update(RALPH_WORK=str(self.tmp / "work"), WORKER_LOG=str(self.worker_log),
                        GATE_LOG=str(self.gate_log),
                        AGENT_CMD_CLAUDE=f"python3 '{worker}' worker-a",
                        AGENT_CMD_CODEX=f"python3 '{worker}' worker-b")
        (self.repo / "plans/p/steps").mkdir(parents=True)
        self.git("init", "-q", "-b", "main", cwd=self.repo)
        self.write("plans/p/goal.md", "# goal\n")
        self.write("plans/p/plan.md", '---\ngist: "Read me when: test"\n---\n# plan\n')
        self.loop_yaml()

    # ---- files and Git ----
    def loop_yaml(self, extra: str = "") -> None:
        self.write("plans/p/loop.yaml", f"gate_shell: bash\n{extra}")

    def write(self, name: str, text: str, root: Path | None = None) -> None:
        path = (root or self.repo) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def git(self, *args: str, cwd: Path | None = None) -> str:
        return subprocess.run(["git", "-C", str(cwd or self.repo), *args], env=self.env, capture_output=True,
                              text=True, check=True).stdout.strip()

    def commit(self, message: str, cwd: Path | None = None) -> str:
        self.git("add", "-A", cwd=cwd)
        self.git("commit", "-q", "-m", message, cwd=cwd)
        return self.git("rev-parse", "HEAD", cwd=cwd)

    def step(self, sid: str, touches: tuple[str, ...], gate: str, depends: str = "",
             root: Path | None = None) -> None:
        listed = "".join(f"  - {t}\n" for t in touches)
        self.write(f"plans/p/steps/{sid}.md",
                   f"---\nid: {sid}\nstatus: pending\ndepends_on: [{depends}]\ntouches:\n{listed}"
                   f"lane: none\ngate: {gate}\n---\n# {sid}\n", root)

    def at_plan(self, name: str) -> str:
        return self.git("show", f"plan/p:{name}")

    def field(self, sid: str, key: str) -> str:
        for line in self.at_plan(f"plans/p/steps/{sid}.md").splitlines():
            if line.startswith(f"{key}:"):
                return line.partition(":")[2].strip()
        return ""

    # ---- driver ----
    def command(self, *, agent: str, jobs: int, iterations: int | None, reconcile: str, verify: bool) -> list[str]:
        if self.shell == "bash":
            names = ("--repo", "--plan", "--agent", "--jobs", "--max-iterations", "--reconcile",
                     "--plan-head", "--reason", "--verify-only")
            cmd = [str(self.runner / "ralph-looper")]
        else:
            names = ("-Repo", "-Plan", "-Agent", "-Jobs", "-MaxIterations", "-Reconcile",
                     "-PlanHead", "-Reason", "-VerifyOnly")
            cmd = ["pwsh", "-NoProfile", "-File", str(self.runner / "ralph-looper.ps1")]
        cmd += [names[0], str(self.repo), names[1], "p", names[2], agent, names[3], str(jobs)]
        if iterations is not None:
            cmd += [names[4], str(iterations)]
        if reconcile:
            cmd += [names[5], reconcile, names[6], self.git("rev-parse", "plan/p"), names[7], "approved amendment"]
        if verify:
            cmd += [names[8]]
        return cmd

    def run(self, *, agent: str = "claude", jobs: int = 2, iterations: int | None = None,
            reconcile: str = "", verify: bool = False) -> tuple[int, str]:
        done = subprocess.run(self.command(agent=agent, jobs=jobs, iterations=iterations, reconcile=reconcile,
                                           verify=verify), env=self.env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=300)
        return done.returncode, done.stdout

    def run_and_kill(self) -> None:
        """Start the loop, wait until the worker saved partial work, then kill -9 the whole run."""
        mark = self.tmp / "saved"
        with open(self.tmp / "killed.out", "w") as out:
            proc = subprocess.Popen(self.command(agent="claude", jobs=2, iterations=None, reconcile="",
                                                 verify=False), env={**self.env, "HANG_MARK": str(mark)},
                                    stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                    start_new_session=True)
            try:
                deadline = time.monotonic() + 120
                while not mark.exists():
                    if proc.poll() is not None or time.monotonic() > deadline:
                        raise AssertionError(f"no partial work: {(self.tmp / 'killed.out').read_text()}")
                    time.sleep(0.05)
            finally:
                kill_session(proc.pid)
                proc.wait(timeout=30)

    # ---- evidence ----
    def launches(self) -> list[dict]:
        if not self.worker_log.exists():
            return []
        return [json.loads(line) for line in self.worker_log.read_text().splitlines()]

    def steps_launched(self) -> list[str]:
        return [r["step"] for r in self.launches()]

    def gates(self) -> list[str]:
        return self.gate_log.read_text().split() if self.gate_log.exists() else []

    def merges(self) -> list[str]:
        if not self.git("branch", "--list", "plan/p"):
            return []
        prefix = "plan(p): merge "
        return sorted(s[len(prefix):] for s in self.git("log", "--format=%s", "plan/p").splitlines()
                      if s.startswith(prefix))

    def outcomes(self) -> list[dict]:
        ledger = self.work / "ledger.jsonl"
        records = [json.loads(line) for line in ledger.read_text().splitlines()] if ledger.exists() else []
        return [r for r in records if r.get("kind") == "outcome"]


class LongRun(unittest.TestCase):
    old: Path

    @classmethod
    def setUpClass(cls) -> None:
        if not shutil.which("pwsh"):
            raise AssertionError("pwsh is not on PATH: the PowerShell replay cannot run")
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.old = Path(tmp.name)
        archive = subprocess.run(["git", "-C", str(HERE), "archive", OLD_RUNNER, "ralph-looper",
                                  "ralph-looper.ps1", "lib", "scripts"], capture_output=True)
        if archive.returncode:
            raise AssertionError(f"cannot read the old runner {OLD_RUNNER}: {archive.stderr.decode()}")
        with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
            tar.extractall(cls.old, filter="data") if hasattr(tarfile, "data_filter") else tar.extractall(cls.old)

    # ---- the long plan ----
    def long_plan(self, runner: Path, shell: str) -> Target:
        t = Target(self, runner, shell)
        t.write("tools/gate.py", GATES)
        t.write("help.md", "users: People with an account.\n")
        t.step("01-api", ("api.txt",), "python3 tools/gate.py api")
        t.step("02-web", ("web.txt",), "python3 tools/gate.py web")
        t.step("03-glossary", ("glossary.md",), "python3 tools/gate.py glossary", "01-api, 02-web")
        t.step("04-close", ("report.md",), "python3 tools/gate.py close", "03-glossary")
        t.commit("init")
        return t

    def amend_scope(self, t: Target) -> None:
        t.step("03-glossary", ("glossary.md", "terms.csv"), "python3 tools/gate.py glossary",
               "01-api, 02-web", t.plan_wt)
        t.commit("amend: the glossary step owns its source", t.plan_wt)

    def add_repair(self, t: Target) -> None:
        t.step("03b-help", ("help.md",), "python3 tools/gate.py help", "03-glossary", t.plan_wt)
        text = (t.plan_wt / "plans/p/steps/04-close.md").read_text()
        t.write("plans/p/steps/04-close.md",
                text.replace("depends_on: [03-glossary]", "depends_on: [03-glossary, 03b-help]"), t.plan_wt)
        t.commit("amend: repair the audit finding before the closing step", t.plan_wt)

    def discard(self, t: Target, sid: str) -> None:
        """The recovery that the old runner permits: remove the stale worktree and its branch."""
        t.git("worktree", "remove", "--force", str(t.work / "worktrees" / sid))
        t.git("branch", "-q", "-D", f"step/p/{sid}")
        (t.work / "base" / sid).unlink(missing_ok=True)
        (t.work / "attempts" / sid).unlink(missing_ok=True)
        path = t.plan_wt / f"plans/p/steps/{sid}.md"
        if "status: blocked" in path.read_text():
            path.write_text(path.read_text().replace("status: blocked", "status: pending"))
            t.commit(f"reopen {sid}", t.plan_wt)

    def interrupted_then_amended(self, t: Target) -> str:
        """Phase 1: two writers merge, the third step saves partial work and the run dies. Then amend."""
        t.run_and_kill()
        self.assertEqual(sorted(t.steps_launched()), ["01-api", "02-web", "03-glossary"])
        self.assertEqual(t.merges(), ["01-api", "02-web"])
        self.assertEqual(t.field("03-glossary", "status"), "pending")
        partial = t.git("rev-parse", "step/p/03-glossary")
        self.assertIn("proposed: users", t.git("show", f"{partial}:glossary.md"))
        self.amend_scope(t)
        return partial

    def assert_audit_finding(self, t: Target, result: tuple[int, str]) -> None:
        self.assertEqual(result[0], 10, result[1])
        self.assertNotIn("ALL STEPS DONE", result[1])
        self.assertEqual(t.field("04-close", "status"), "pending")
        # The bash driver puts gate stderr in .out. The PowerShell driver puts it in .out.err.
        logs = "".join(p.read_text() for p in sorted((t.work / "logs").glob("gate-04-close.out*")))
        self.assertIn("audit: no help for route ['home']", logs)

    def finish(self, t: Target, partial: str, gate: str, began: float, label: str) -> dict:
        """Check the final artifact with the original closing gate, then count."""
        self.assertEqual(t.merges(), ["01-api", "02-web", "03-glossary", "03b-help", "04-close"])
        self.assertEqual(t.field("04-close", "gate"), gate)
        counts = {"launches": len(t.launches()), "merges": len(t.merges()), "gate_runs": len(t.gates()),
                  "stale_launches": sum(r["stale"] for r in t.launches()),
                  "repair_steps": len(list((t.plan_wt / "plans/p/steps").glob("*b-*.md"))),
                  "partial_work_kept": subprocess.run(["git", "-C", str(t.repo), "merge-base", "--is-ancestor",
                                                       partial, "plan/p"]).returncode == 0}
        subprocess.run(["bash", "-c", gate], cwd=t.plan_wt, env=t.env, check=True)
        print(f"\nREPLAY {label}: {json.dumps(counts)} seconds={time.monotonic() - began:.1f}", file=sys.stderr)
        return counts

    def replay_integrated(self, shell: str) -> None:
        began = time.monotonic()
        t = self.long_plan(HERE, shell)
        partial = self.interrupted_then_amended(t)
        gate = "python3 tools/gate.py close"
        self.assertEqual(t.field("04-close", "gate"), gate)

        # Restart with another worker: the stale step starts no worker.
        rc, out = t.run(agent="codex")
        self.assertEqual((rc, len(t.launches())), (11, 3), out)
        self.assertIn("AMENDED STEP 03-glossary", out)
        self.assertNotIn("ALL STEPS DONE", out)
        rc, out = t.run(agent="codex", reconcile="03-glossary")
        self.assertEqual((rc, len(t.launches())), (0, 3), out)

        self.assert_audit_finding(t, t.run(agent="codex", iterations=2))
        resumed = t.launches()[3]
        self.assertEqual(resumed, {"step": "03-glossary", "worker": "worker-b", "stale": False, "reused": True})

        self.add_repair(t)
        rc, out = t.run(agent="codex")
        self.assertEqual((rc, t.steps_launched()[5:]), (11, ["03b-help"]), out)
        self.assertIn("AMENDED STEP 04-close", out)
        self.assertEqual(t.field("04-close", "status"), "pending")
        rc, out = t.run(agent="codex", reconcile="04-close", verify=True)
        self.assertEqual((rc, len(t.launches())), (0, 6), out)
        rc, out = t.run(agent="codex")
        self.assertEqual((rc, len(t.launches())), (0, 6), out)
        self.assertIn("ALL STEPS DONE", out)
        self.assertEqual({r["worker"] for r in t.launches()[3:]}, {"worker-b"})

        counts = self.finish(t, partial, gate, began, f"integrated/{shell}")
        self.assertEqual(counts, {"launches": 6, "merges": 5, "gate_runs": 6, "stale_launches": 0,
                                  "repair_steps": 1, "partial_work_kept": True})

    def test_integrated_runner_bash(self) -> None:
        self.replay_integrated("bash")

    def test_integrated_runner_pwsh(self) -> None:
        self.replay_integrated("pwsh")

    def test_old_runner_bash(self) -> None:
        began = time.monotonic()
        t = self.long_plan(self.old, "bash")
        partial = self.interrupted_then_amended(t)
        gate = "python3 tools/gate.py close"

        rc, out = t.run(agent="codex")  # the stale worktree runs until the step is blocked
        self.assertEqual((rc, t.steps_launched()[3:]), (11, ["03-glossary"] * 3), out)
        self.assertEqual(t.field("03-glossary", "status"), "blocked")
        self.discard(t, "03-glossary")
        self.assert_audit_finding(t, t.run(agent="codex", iterations=2))

        self.add_repair(t)
        rc, out = t.run(agent="codex")
        self.assertEqual(rc, 11, out)
        self.assertEqual(t.field("04-close", "status"), "blocked")
        self.discard(t, "04-close")
        rc, out = t.run(agent="codex")
        self.assertEqual(rc, 0, out)

        counts = self.finish(t, partial, gate, began, f"{OLD_RUNNER}/bash")
        self.assertEqual(counts, {"launches": 12, "merges": 5, "gate_runs": 11, "stale_launches": 5,
                                  "repair_steps": 1, "partial_work_kept": False})

    def test_old_runner_pwsh_cannot_run(self) -> None:
        """The PowerShell driver at the old revision fails before any worker (see step 00b)."""
        t = self.long_plan(self.old, "pwsh")
        rc, out = t.run()
        self.assertNotEqual(rc, 0, out)
        self.assertIn("call depth overflow", out)
        self.assertNotIn("ALL STEPS DONE", out)
        self.assertEqual((t.launches(), t.merges()), ([], []), out)

    def withheld_repair(self, shell: str) -> None:
        t = self.long_plan(HERE, shell)
        self.interrupted_then_amended(t)
        rc, out = t.run(agent="codex", reconcile="03-glossary")
        self.assertEqual(rc, 0, out)
        self.assert_audit_finding(t, t.run(agent="codex", iterations=2))
        for _ in range(2):  # no repair: more runs cannot make the plan pass
            rc, out = t.run(agent="codex")
            self.assertEqual(rc, 11, out)
            self.assertNotIn("ALL STEPS DONE", out)
        self.assertEqual(t.field("04-close", "status"), "blocked")
        self.assertNotIn("04-close", t.merges())
        # Stop rule of step 03b: no change in the second attempt, so 2 launches.
        self.assertEqual(t.steps_launched().count("04-close"), 2)
        self.assertNotIn("merged", [r["disposition"] for r in t.outcomes() if r["step"] == "04-close"])

    def test_withheld_repair_fails_bash(self) -> None:
        self.withheld_repair("bash")

    def test_withheld_repair_fails_pwsh(self) -> None:
        self.withheld_repair("pwsh")


class NoFalseSuccess(unittest.TestCase):
    """A timeout, an unmerged step or a blocked run must not look successful."""

    def failed(self, shell: str, gate: str, extra: str = "", agent: str = "",
               iterations: int | None = None) -> tuple[Target, int, str]:
        t = Target(self, HERE, shell)
        t.loop_yaml(f"max_attempts: 1\n{extra}")
        t.step("01-a", ("a.txt",), gate)
        t.commit("init")
        if agent:
            script = t.tmp / "other.py"
            script.write_text(agent, encoding="utf-8")
            t.env["AGENT_CMD_CLAUDE"] = f"python3 '{script}'"
        else:
            t.env["AGENT_CMD_CLAUDE"] = "python3 -c \"print('{}')\""
        rc, out = t.run(iterations=iterations)
        self.assertNotEqual(rc, 0, out)
        self.assertNotIn("ALL STEPS DONE", out)
        self.assertEqual(t.merges(), [], out)
        self.assertNotEqual(t.field("01-a", "status"), "done")
        self.assertNotIn("merged", [r["disposition"] for r in t.outcomes()])
        return t, rc, out

    def test_gate_timeout_blocks(self) -> None:
        for shell in SHELLS:
            with self.subTest(shell):
                t, rc, out = self.failed(shell, "sleep 20", "gate_timeout_minutes: 0.02\n")
                self.assertEqual((rc, t.field("01-a", "status")), (11, "blocked"), out)
                self.assertTrue(t.outcomes()[-1]["gate_timeout"])
                rc, out = t.run()  # a blocked plan stays unsuccessful after a restart
                self.assertEqual(rc, 11, out)
                self.assertNotIn("ALL STEPS DONE", out)

    def test_worker_timeout_blocks(self) -> None:
        for shell in SHELLS:
            with self.subTest(shell):
                t, rc, out = self.failed(shell, "test -f a.txt", "step_timeout_minutes: 0.02\n",
                                         "import time\ntime.sleep(20)\n")
                self.assertEqual(rc, 11, out)
                self.assertTrue(t.outcomes()[-1]["worker_timeout"])

    def test_bash_distinguishes_timeout_from_exit_124_with_fixed_clock(self) -> None:
        t = Target(self, HERE, "bash")
        t.loop_yaml("max_attempts: 1\ngate_timeout_minutes: 0.02\n")
        t.step("01-a", ("a.txt",), "trap 'sleep 1; echo gate cleanup complete; exit 0' TERM; sleep 20")
        t.commit("init")
        fake_date = t.tmp / "date"
        fake_date.write_text(
            '#!/bin/sh\nif [ "$1" = +%s%3N ]; then echo 1700000000000; exit 0; fi\n'
            'PATH="$TIMEOUT_TEST_PATH" exec date "$@"\n',
            encoding="utf-8",
        )
        fake_date.chmod(0o755)
        t.env.update(TIMEOUT_TEST_PATH=t.env["PATH"], PATH=f"{t.tmp}{os.pathsep}{t.env['PATH']}",
                     AGENT_CMD_CLAUDE="exit 124")

        rc, out = t.run()

        self.assertEqual((rc, t.field("01-a", "status")), (11, "blocked"), out)
        outcome = t.outcomes()[-1]
        self.assertEqual((outcome["worker_exit"], outcome["worker_timeout"]), (124, False))
        self.assertEqual((outcome["gate_exit"], outcome["gate_timeout"]), (124, True))
        self.assertIn("gate cleanup complete", (t.work / "logs/gate-01-a.out").read_text())

    def test_merge_conflict_is_not_a_merge(self) -> None:
        agent = ('import os, subprocess\nfrom pathlib import Path\n'
                 'plan = os.environ["RALPH_WORK"] + "/demo/p/worktrees/_plan"\n'
                 'for root, text in ((".", "step"), (plan, "plan")):\n'
                 '    Path(root, "a.txt").write_text(text)\n'
                 '    subprocess.run(["git", "-C", root, "add", "a.txt"], check=True)\n'
                 '    subprocess.run(["git", "-C", root, "commit", "-q", "-m", text], check=True)\n')
        for shell in SHELLS:
            with self.subTest(shell):
                t, rc, out = self.failed(shell, "test -f a.txt", agent=agent, iterations=1)
                self.assertEqual(rc, 10, out)
                self.assertIn("MERGE CONFLICT", out)
                self.assertEqual((t.outcomes()[-1]["stage"], t.outcomes()[-1]["gate"]), ("merge", "pass"))

    def test_a_skipped_platform_suite_says_not_run(self) -> None:
        """tests/run-pwsh.sh exits 0 without pwsh. Thus each gate and CI also run `command -v pwsh`."""
        with tempfile.TemporaryDirectory() as tmp:
            bash = shutil.which("bash")
            run = subprocess.run([bash, str(HERE / "tests/run-pwsh.sh")], env={"PATH": tmp},
                                 capture_output=True, text=True)
        self.assertEqual((run.returncode, run.stdout.strip()), (0, "PowerShell test NOT RUN: pwsh not installed"))
        workflow = (HERE / ".github/workflows/context.yml").read_text(encoding="utf-8")
        self.assertIn("command -v pwsh && bash tests/run-pwsh.sh", workflow)


class PlannerWorkflow(unittest.TestCase):
    """docs/planning.md on a target with and without the template preflight, through both drivers."""

    checker: str
    source: str

    @classmethod
    def setUpClass(cls) -> None:
        template = os.environ.get("TEMPLATE_REPO")
        if template:
            cls.checker = subprocess.run(["git", "-C", template, "show", f"{TEMPLATE_PIN}:scripts/plan_preflight.py"],
                                         capture_output=True, text=True, check=True).stdout
            cls.source = f"repo-template {TEMPLATE_PIN[:7]}"
        else:
            cls.checker, cls.source = STAND_IN, "stand-in"

    def target(self, shell: str, checker: bool) -> Target:
        t = Target(self, HERE, shell)
        t.env["CHECK_LOG"] = str(t.tmp / "checks")
        t.env["AGENT_CMD_CLAUDE"] = f"python3 '{t.tmp / 'writer.py'}'"
        (t.tmp / "writer.py").write_text(
            "import os\nfrom pathlib import Path\nsid = os.environ['RALPH_STEP']\n"
            "Path(sid + '.out').write_text(sid)\n"
            "with open(os.environ['WORKER_LOG'], 'a') as log:\n"
            "    log.write('{\"step\": \"%s\"}\\n' % sid)\n"
            "print('{\"result\": \"done\"}')\n", encoding="utf-8")
        t.write("scripts/check_context.py", "# The controls of this scratch target.\n")
        if checker:
            t.write("scripts/plan_preflight.py", self.checker)
        # 02-b and 03-c become ready together after 01-a and write one file: a latent conflict.
        self.latent_step(t, "01-a", "", ())
        self.latent_step(t, "02-b", "01-a", ("shared.txt",))
        self.latent_step(t, "03-c", "01-a", ("shared.txt",))
        t.commit("init")
        return t

    def latent_step(self, t: Target, sid: str, depends: str, extra: tuple[str, ...], root: Path | None = None) -> None:
        t.step(sid, (f"{sid}.out", *extra), f"test -f scripts/check_context.py && test -f {sid}.out", depends, root)

    def first_batch(self, t: Target, root: Path) -> list[str]:
        out = subprocess.run([sys.executable, "-I", str(HERE / "lib/pick_step.py"), "ready", str(root / "plans/p"),
                              "--max", "2"], capture_output=True, text=True, check=True).stdout
        return [json.loads(line)["id"] for line in out.splitlines()]

    def manual_check(self, t: Target, root: Path) -> int:
        return subprocess.run([sys.executable, "scripts/plan_preflight.py", "plans/p"], cwd=root, env=t.env,
                              capture_output=True).returncode

    def test_checker_stops_the_first_worker_until_the_plan_is_correct(self) -> None:
        for shell in SHELLS:
            with self.subTest(shell):
                t = self.target(shell, checker=True)
                self.assertEqual(self.first_batch(t, t.repo), ["01-a"])  # the picker cannot see it yet
                self.assertEqual(self.manual_check(t, t.repo), 1)
                rc, out = t.run()
                self.assertEqual((rc, t.launches()), (11, []), out)
                self.assertIn("PREFLIGHT FAILED: no worker started", out)
                self.assertIn("02-b and 03-c", out)
                self.latent_step(t, "03-c", "02-b", ("shared.txt",), t.plan_wt)
                t.commit("order the writers", t.plan_wt)
                self.assertEqual(self.manual_check(t, t.plan_wt), 0)
                rc, out = t.run()
                self.assertEqual((rc, t.steps_launched()), (0, ["01-a", "02-b", "03-c"]), out)
                self.assertIn("preflight: passed at plan commit", out)
                print(f"\nPLANNER {shell}: checker={self.source}: conflict exit 11, 0 launches; "
                      "corrected exit 0, 3 launches", file=sys.stderr)

    def test_legacy_target_reports_the_missing_checker(self) -> None:
        for shell in SHELLS:
            with self.subTest(shell):
                t = self.target(shell, checker=False)
                self.assertEqual(self.first_batch(t, t.repo), ["01-a"])
                rc, out = t.run()
                self.assertEqual(rc, 0, out)
                self.assertEqual(sorted(t.steps_launched()), ["01-a", "02-b", "03-c"])
                self.assertIn("has no scripts/plan_preflight.py. The plan is NOT CHECKED", out)
                self.assertNotIn("preflight: passed", out)
                print(f"\nPLANNER {shell}: no checker: NOT CHECKED notice, exit 0, 3 launches", file=sys.stderr)


if __name__ == "__main__":
    unittest.main()

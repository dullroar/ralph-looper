#!/usr/bin/env python3
"""Run me when: I changed lib/retry.py, the retry code of ralph-looper or ralph-looper.ps1, or tests/fake-agent.sh.

Tests the stop rules for retries (design: plans/archive/test-scheduling/design.md, "Stop rules for retries").
  1. The decision of lib/retry.py: each rule, with a clean control. No driver, no Git.
  2. The saved state: a decision that survives a kill, and an old work directory without the new files.
  3. Both drivers (bash and PowerShell) with a fake agent. For each case it counts the worker launches.
     The old driver launched a worker on each attempt up to max_attempts (3 here):

       case                                                         old  new
       the worker says `blocked` three times                          3    1
       the worker says `partial` and commits nothing                  3    1
       the worker says `partial`, commits progress, then finishes     2    2
       the worker reaches the timeout and commits nothing             3    1
       the worker reaches the timeout with a commit, then finishes    2    2
       the worker says `done`, the gate fails, the next one repairs   2    2
       the worker changes nothing in the second attempt               3    2
       a script step fails and the plan commit does not change        3    1
       a script step fails, the plan is amended, the step passes      2    2

Usage: test_retry_policy.py [--driver bash|pwsh|both|none] [--only smoke]
Default: unit tests, then both drivers. `--driver none` runs the unit tests only. `--only smoke` runs three
driver cases (a stop, a repair and the kill). Needs git, bash, flock, python3 and, for the PowerShell cases,
pwsh. Costs no tokens."""
import argparse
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

# The scratch repositories commit with this identity; a CI runner has no global git identity.
for _k, _v in (("GIT_AUTHOR_NAME", "t"), ("GIT_AUTHOR_EMAIL", "t@example.com"),
               ("GIT_COMMITTER_NAME", "t"), ("GIT_COMMITTER_EMAIL", "t@example.com")):
    os.environ.setdefault(_k, _v)

HERE = Path(__file__).resolve().parent.parent
RETRY = HERE / "lib" / "retry.py"
REPORT_TEST = HERE / "tests" / "test_report.py"
FAKE = HERE / "tests" / "fake-agent.sh"


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def retry(*args, expect=0):
    r = subprocess.run([sys.executable, "-I", str(RETRY), *args], capture_output=True, text=True)
    check(r.returncode == expect, f"retry.py {' '.join(args)}: exit {r.returncode}, expected {expect}: {r.stderr}")
    return r.stdout.strip()


def decide(**kw):
    flags = {"result": "done", "timeout": "false", "route": "claude", "tree-before": "T0", "tree-after": "T1",
             "last-tree": "", "base": "P1", "last-base": ""}
    flags.update({k.replace("_", "-"): v for k, v in kw.items()})
    args = [x for k, v in flags.items() if v != "" for x in (f"--{k}", v)]
    return retry("decide", *args)


def unit():
    # each stop rule, with the clean control next to it
    check(decide(result="blocked") == "stop worker-blocked", "blocked must stop")
    check(decide(result="done") == "retry", "control: done with a changed tree must retry")
    check(decide(result="partial", tree_after="T0") == "stop no-progress", "partial without new content must stop")
    check(decide(result="partial") == "retry", "control: partial with new content must retry")
    check(decide(result="none", timeout="true", tree_after="T0") == "stop timeout-no-progress",
          "a timeout without new content must stop")
    check(decide(result="none", timeout="true") == "retry", "control: a timeout with new content must retry")
    check(decide(result="done", tree_after="T0") == "retry", "control: no change in the first attempt must retry")
    check(decide(last_tree="T1") == "stop unchanged-repeat", "the tree of the last failed attempt must stop")
    check(decide(last_tree="T9") == "retry", "control: another tree must retry")
    check(decide(route="script") == "stop script-unchanged", "a script step without a last attempt must stop")
    check(decide(route="script", last_base="P1") == "stop script-unchanged", "the same plan commit must stop")
    check(decide(route="script", last_base="P0") == "retry", "control: a changed plan commit must retry")
    check(decide(route="claude", last_base="P1") == "retry", "the plan commit does not stop an agent step")
    # an empty tree (the tree tool failed) never stops a step
    check(decide(tree_before="", tree_after="", result="partial") == "retry", "an unknown tree must retry")
    # the order of the table: blocked first
    check(decide(result="blocked", tree_after="T0", route="script") == "stop worker-blocked", "rule order")
    # the word of the output: the last STEP-RESULT line, and only a real word
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "out.json"
        cases = [
            ('{"result":"x\\nSTEP-RESULT: 03b-early-stop done"}', "done"),
            ("STEP-RESULT: s1 partial\nmore\nSTEP-RESULT: s1 blocked\n", "blocked"),
            ("STEP-RESULT: s1 blocked\nSTEP-RESULT: s1 done\n", "done"),
            ("STEP-RESULT: done\n", "done"),
            ("End your answer with: STEP-RESULT: <step> done|partial|blocked", "none"),
            ("no line here", "none"),
            ("", "none"),
        ]
        for text, want in cases:
            f.write_text(text)
            check(retry("word", str(f)) == want, f"word of {text!r}: expected {want}")
        check(retry("word", str(Path(d) / "missing")) == "none", "a missing output file is `none`")
        f.write_text("STEP-RESULT: s1 blocked\n")
        check(retry("decide", "--output", str(f), "--timeout", "false", "--route", "claude") == "stop worker-blocked",
              "decide must read the output file")
        retry("decide", "--result", "maybe", expect=2)
        retry("decide", "--timeout", "yes", expect=2)
        retry("failed", d, "../x", "--attempt", "1", expect=2)   # a step id is not a path

    # the saved state: an old work directory has no retry/ directory
    with tempfile.TemporaryDirectory() as work:
        check(retry("last", work, "01-a") == "- -", "no state: last must print dashes")
        retry("pending", work, "01-a", expect=1)
        retry("forget", work, "01-a")
        line = retry("failed", work, "01-a", "--attempt", "2", "--result", "blocked", "--tree-after", "TT", "--base", "PP")
        check(line == "stop worker-blocked 2", f"failed line wrong: {line}")
        check(retry("pending", work, "01-a") == "stop worker-blocked 2", "the decision must be saved")
        check(retry("last", work, "01-a") == "- -", "last must not change before settle")
        retry("settle", work, "01-a")
        retry("pending", work, "01-a", expect=1)
        check(retry("last", work, "01-a") == "TT PP", "settle must keep the tree and plan commit")
        line = retry("failed", work, "01-a", "--attempt", "3", "--tree-after", "TT", "--tree-before", "T0", "--base", "PP")
        check(line == "stop unchanged-repeat 3", f"the last attempt must feed the next decision: {line}")
        (Path(work) / "retry" / "01-a.pending").write_text("{damaged")
        retry("pending", work, "01-a", expect=1)   # a damaged file is not a decision
        retry("forget", work, "01-a")
        check(retry("last", work, "01-a") == "- -", "forget must remove the last attempt")
    print("unit tests: PASS")


# ---- driver cases ----
class Lab:
    def __init__(self, tmp: Path, driver: str):
        self.tmp, self.driver = tmp, driver
        self.repo, self.work = tmp / "demo", tmp / "work"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        (self.repo / "README.md").write_text("demo\n")
        self.commit("init")

    def git(self, *args, cwd=None):
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
                   GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")
        r = subprocess.run(["git", "-C", str(cwd or self.repo), *args], capture_output=True, text=True, env=env)
        return r

    def commit(self, msg):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", msg)

    def plan(self, name, steps, loop=""):
        """steps: a list of (id, extra front matter lines). Each step has the gate `test -f <id>.out`."""
        p = self.repo / "plans" / name
        (p / "steps").mkdir(parents=True)
        (p / "goal.md").write_text("# goal\n")
        (p / "plan.md").write_text('---\ngist: "Read me when: test"\n---\n# plan\n')
        (p / "loop.yaml").write_text(f"gate_shell: bash\nmax_attempts: 3\n{loop}")
        for sid, extra in steps:
            (p / "steps" / f"{sid}.md").write_text(
                f"---\nid: {sid}\nstatus: pending\ndepends_on: []\ntouches:\n  - {sid}.out\n  - {sid}.part\n"
                f"lane: none\ngate: test -f {sid}.out\n{extra}---\n# {sid}\n")
        self.commit(f"plan {name}")

    def env(self, **extra):
        env = {k: v for k, v in os.environ.items() if not k.startswith("AGENT_CMD") and k != "LOCAL_AGENT_CMD"
               and not k.startswith("FAKE_") and k not in ("MAX_ATTEMPTS", "STEP_TIMEOUT_MIN")}
        env.update(RALPH_WORK=str(self.work), AGENT_CMD=f"bash {FAKE}", RALPH_AGENT="claude", SLEEP_SECS="0",
                   GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t",
                   GIT_COMMITTER_EMAIL="t@example.com", FAKE_SLEEP="0")
        env.update(extra)
        return env

    def command(self, plan):
        if self.driver == "bash":
            return [str(HERE / "ralph-looper"), "--repo", str(self.repo), "--plan", plan]
        return ["pwsh", "-NoProfile", "-File", str(HERE / "ralph-looper.ps1"), "-Repo", str(self.repo), "-Plan", plan]

    def run(self, plan, **env):
        """Run the driver until it ends. Return (exit code, worker launches)."""
        calls = self.tmp / f"{plan}.calls"
        e = self.env(FAKE_LOG=str(calls), FAKE_SEQ_DIR=str(self.tmp / f"{plan}.seq"), **env)
        r = subprocess.run(self.command(plan), capture_output=True, text=True, env=e, timeout=300)
        (self.tmp / f"{plan}.out").write_text(r.stdout + r.stderr)
        return r.returncode, self.launches(plan)

    def launches(self, plan):
        f = self.tmp / f"{plan}.calls"
        return len(f.read_text().splitlines()) if f.exists() else 0

    def pdir(self, plan):
        return self.work / "demo" / plan

    def status(self, plan, sid):
        r = self.git("show", f"plan/{plan}:plans/{plan}/steps/{sid}.md")
        for line in r.stdout.splitlines():
            if line.startswith("status:"):
                return line.split(":", 1)[1].strip()
        return "?"

    def driver_out(self, plan):
        return (self.pdir(plan) / "driver.out").read_text()

    def outcome(self, plan, sid, *pairs):
        r = subprocess.run([sys.executable, "-I", str(REPORT_TEST), "--check-outcome",
                            str(self.pdir(plan) / "ledger.jsonl"), sid, *pairs], capture_output=True, text=True)
        check(r.returncode == 0, f"{self.driver} {plan}: outcome record: {r.stdout}{r.stderr}")

    def expect(self, plan, sid, rc, launches, want_rc, want_launches, reason=None):
        who = f"{self.driver} {plan}"
        check(rc == want_rc, f"{who}: exit {rc}, expected {want_rc}\n{self.driver_out(plan)}")
        check(launches == want_launches, f"{who}: {launches} worker launches, expected {want_launches}")
        done = want_rc == 0
        check(self.status(plan, sid) == ("done" if done else "blocked"), f"{who}: step status {self.status(plan, sid)}")
        out = self.driver_out(plan)
        if reason:
            need = f"NEEDS ORCHESTRATOR: {sid}: {reason} (see Resume notes and logs/gate-{sid}.out)"
            check(need in out, f"{who}: no line `{need}`")
            log = self.git("log", "--format=%s", f"plan/{plan}").stdout
            check(f"{sid} blocked: {reason}" in log, f"{who}: the blocking commit has no reason:\n{log}")
            self.outcome(plan, sid, 'disposition="escalated"', f'reason="{reason}"')
            check((self.pdir(plan) / "attempts" / sid).read_text().strip() == str(want_launches),
                  f"{who}: the attempt count is not the number of launches")
        else:
            check("NEEDS ORCHESTRATOR" not in out, f"{who}: a stop where none was due")
            if not done:
                self.outcome(plan, sid, 'disposition="failed"')
                check(f"{sid} blocked: after 3 attempts" in self.git("log", "--format=%s", f"plan/{plan}").stdout,
                      f"{who}: no block after max_attempts")


def agent_case(lab, name, seq, launches, rc, reason=None, loop=""):
    lab.plan(name, [("01-x", "")], loop)
    got_rc, got = lab.run(name, FAKE_SEQ=seq)
    lab.expect(name, "01-x", got_rc, got, rc, launches, reason)


TIMEOUT = "step_timeout_minutes: 0.02\n"


def script_cases(lab):
    calls = lab.tmp / "script.calls"
    run = f"echo x >> {calls}; exit 1"
    lab.plan("scr", [("01-x", f"agent: script\nrun: {run}\n")])
    rc, _ = lab.run("scr")
    n = len(calls.read_text().splitlines())
    check(rc == 11 and n == 1, f"{lab.driver} script: exit {rc}, {n} launches, expected 11 and 1")
    check("NEEDS ORCHESTRATOR: 01-x: script-unchanged" in lab.driver_out("scr"), "script: no NEEDS line")
    lab.outcome("scr", "01-x", 'disposition="escalated"', 'reason="script-unchanged"', 'route="script"')

    # the orchestrator amends the plan, reopens the step and resets its attempts: the step passes
    def amend(plan, new_run):
        pwt = lab.pdir(plan) / "worktrees" / "_plan"
        f = pwt / "plans" / plan / "steps" / "01-x.md"
        lines = []
        for line in f.read_text().splitlines():
            if line.startswith("status:"):
                line = "status: pending"
            elif line.startswith("run:"):
                line = f"run: {new_run}"
            lines.append(line)
        f.write_text("\n".join(lines) + "\n")
        lab.git("add", "-A", cwd=pwt)
        lab.git("commit", "-q", "-m", f"amend {plan}", cwd=pwt)
        (lab.pdir(plan) / "attempts" / "01-x").unlink()
        lab.git("worktree", "remove", "--force", str(lab.pdir(plan) / "worktrees" / "01-x"))
        lab.git("branch", "-q", "-D", f"step/{plan}/01-x")
        (lab.pdir(plan) / "base" / "01-x").unlink()

    amend("scr", f"echo x >> {calls}; echo made > 01-x.out")
    rc, _ = lab.run("scr")
    n = len(calls.read_text().splitlines())
    check(rc == 0 and n == 2, f"{lab.driver} script amended: exit {rc}, {n} launches, expected 0 and 2")
    check(lab.status("scr", "01-x") == "done", "script amended: step not done")

    # the amended step fails again. The plan commit differs from the one of the last failed attempt, so it retries
    # one time. The next failure has the same plan commit: it stops.
    calls2 = lab.tmp / "script2.calls"
    lab.plan("scr2", [("01-x", f"agent: script\nrun: echo x >> {calls2}; exit 1\n")])
    lab.run("scr2")
    amend("scr2", f"echo y >> {calls2}; exit 1")
    rc, _ = lab.run("scr2")
    n = len(calls2.read_text().splitlines())
    check(rc == 11 and n == 3, f"{lab.driver} script amended and failing: exit {rc}, {n} launches, expected 11 and 3")
    check("NEEDS ORCHESTRATOR: 01-x: script-unchanged" in lab.driver_out("scr2"), "scr2: no NEEDS line")


def kill_cases(lab):
    """A kill between the failed attempt and its decision. The saved decision is applied before any worker starts."""
    for name, result, launches, rc in (("crash-stop", "blocked", 0, 11), ("crash-retry", "done", 1, 0)):
        lab.plan(name, [("01-x", "")])
        calls = lab.tmp / f"{name}.calls"
        e = lab.env(FAKE_LOG=str(calls), FAKE_SEQ_DIR=str(lab.tmp / f"{name}.seq"), FAKE_SLEEP="60")
        proc = subprocess.Popen(lab.command(name), env=e, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True)
        end = time.time() + 60
        while time.time() < end and not (calls.exists() and calls.read_text().strip()):
            time.sleep(0.2)
        check(calls.exists(), f"{lab.driver} {name}: the first worker did not start")
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()
        time.sleep(1)
        check((lab.pdir(name) / "worktrees" / "01-x").is_dir(), f"{lab.driver} {name}: no worktree after the kill")
        # the state that the driver leaves after a failed attempt and before it applies the decision
        retry("failed", str(lab.pdir(name)), "01-x", "--attempt", "1", "--result", result, "--timeout", "false",
              "--route", "claude", "--tree-before", "a", "--tree-after", "b", "--base", "c")
        calls.unlink()
        rc_got, got = lab.run(name)
        check(rc_got == rc and got == launches,
              f"{lab.driver} {name}: exit {rc_got} and {got} launches, expected {rc} and {launches}")
        retry("pending", str(lab.pdir(name)), "01-x", expect=1)
        if result == "blocked":
            check(lab.status(name, "01-x") == "blocked", f"{name}: the saved stop was not applied")
            check("NEEDS ORCHESTRATOR: 01-x: worker-blocked" in lab.driver_out(name), f"{name}: no NEEDS line")
        else:
            check(lab.status(name, "01-x") == "done", f"{name}: the saved retry did not run")
            # the saved attempt number counts: this launch was attempt 2
            r = [json.loads(x) for x in (lab.pdir(name) / "ledger.jsonl").read_text().splitlines() if x.strip()]
            check([x["attempt"] for x in r if x.get("kind") == "start"][-1] == 2, f"{name}: wrong attempt number")


def drivers_cases(lab):
    agent_case(lab, "blocked3", "blocked:none", 1, 11, "worker-blocked")
    agent_case(lab, "blocked-control", "done:part", 3, 11)          # same failures, no stop word
    agent_case(lab, "partial-none", "partial:none", 1, 11, "no-progress")
    agent_case(lab, "partial-progress", "partial:part,done:full", 2, 0)
    agent_case(lab, "timeout-none", "done:none:sleep", 1, 11, "timeout-no-progress", TIMEOUT)
    agent_case(lab, "timeout-commit", "done:part:sleep,done:full", 2, 0, None, TIMEOUT)
    agent_case(lab, "repair", "done:part,done:full", 2, 0)
    agent_case(lab, "unchanged", "done:part,done:none", 2, 11, "unchanged-repeat")
    # a worker word can stop a step, never pass one. A `blocked` word with a passing gate still merges.
    agent_case(lab, "blocked-but-passes", "blocked:full", 1, 0)
    # a stop does not stop independent steps
    lab.plan("indep", [("01-x", ""), ("02-y", "")])
    rc, n = lab.run("indep", FAKE_SEQ_01_X="blocked:none", FAKE_SEQ_02_Y="done:full")
    check(rc == 11 and n == 2, f"{lab.driver} indep: exit {rc}, {n} launches, expected 11 and 2")
    check(lab.status("indep", "01-x") == "blocked" and lab.status("indep", "02-y") == "done",
          f"{lab.driver} indep: the independent step must run")
    script_cases(lab)
    kill_cases(lab)
    # the report counts the stops by reason and the attempts by number
    ledgers = [str(p / "ledger.jsonl") for p in sorted((lab.work / "demo").iterdir()) if (p / "ledger.jsonl").exists()]
    r = subprocess.run([sys.executable, "-I", str(HERE / "lib" / "report.py"), "--format", "json",
                        *[x for led in ledgers for x in ("--ledger", led)]], capture_output=True, text=True)
    check(r.returncode == 0, f"report failed: {r.stderr}")
    data = json.loads(r.stdout)
    reasons = {x["reason"]: x["steps"] for x in data["escalated"]}
    # worker-blocked: blocked3 and indep. The stop of crash-stop is applied after a restart. The killed attempt has
    # no outcome record, so the report shows it as an incomplete launch and not as an escalation.
    check(reasons.get("worker-blocked") == 2 and reasons.get("no-progress") == 1
          and reasons.get("timeout-no-progress") == 1 and reasons.get("unchanged-repeat") == 1
          and reasons.get("script-unchanged") == 2, f"report: escalated by reason wrong: {reasons}")
    check(data["attempts_by_number"][0]["attempt"] == 1 and any(x["merges"] for x in data["attempts_by_number"]),
          f"report: attempts by number wrong: {data['attempts_by_number']}")


def run_driver(driver, smoke=False):
    with tempfile.TemporaryDirectory() as tmp:
        lab = Lab(Path(tmp), driver)
        if smoke:
            agent_case(lab, "blocked3", "blocked:none", 1, 11, "worker-blocked")
            agent_case(lab, "repair", "done:part,done:full", 2, 0)
            kill_cases(lab)
        else:
            drivers_cases(lab)


class RetryPolicy(unittest.TestCase):
    """The test runner of the CI groups loads this file with unittest."""

    def test_decisions_and_saved_state(self):
        unit()

    @unittest.skipUnless(shutil.which("flock"), "flock is not installed")
    def test_bash_driver(self):
        run_driver("bash")

    @unittest.skipUnless(shutil.which("pwsh"), "pwsh is not installed")
    def test_pwsh_driver(self):
        run_driver("pwsh")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--driver", choices=("bash", "pwsh", "both", "none"), default="both")
    ap.add_argument("--only", choices=("", "smoke"), default="", help="smoke: three driver cases")
    a = ap.parse_args()
    try:
        unit()
        drivers = {"both": ["bash", "pwsh"], "none": []}.get(a.driver, [a.driver])
        for driver in drivers:
            if driver == "pwsh" and not shutil.which("pwsh"):
                print("PowerShell cases NOT RUN: pwsh not installed")
                continue
            if driver == "bash" and not shutil.which("flock"):
                print("bash cases NOT RUN: flock not installed")
                continue
            run_driver(driver, a.only == "smoke")
            print(f"{driver} driver cases: PASS")
    except AssertionError as exc:
        print("FAIL:", exc)
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())

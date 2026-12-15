#!/usr/bin/env python3
"""Run me when: I changed the evidence records or the gate time of ralph-looper, ralph-looper.ps1 or lib/usage.py.

Tests that both drivers record each driver gate (design: plans/archive/test-scheduling/design.md, "Evidence records").
Scratch repositories, a fake agent, no model, no network. For each driver it runs these cases and counts the records:

  pass         one record (kind gate, level focused, result pass, exact), the step evidence names the tree,
               the usage ledger has the gate time on the gate line and the outcome line
  failed gate  one record, result fail
  timeout      one record, result timeout, the timeout flag set
  gate change  a gate that changes a tracked file: exact is false, with the path, and the result line says so
  script step  one record
  operator     a waiting gate gives a fail record, the passing gate gives a pass record
  kill -9      the killed attempt has no record; the restart has one
  --evidence   read-only: it starts no worker, runs no gate and writes no record
  capability   `evidence-records`

Usage: test_driver_evidence.py [--driver bash|pwsh|both]
Needs git, bash, flock, python3 and, for the PowerShell driver, pwsh. Costs no tokens."""
import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
FAKE = HERE / "tests" / "fake-agent.sh"
# The scratch repositories commit with this identity; a CI runner has no global git identity.
os.environ.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t",
                  GIT_COMMITTER_EMAIL="t@example.com")
REPORT_TEST = HERE / "tests" / "test_report.py"
STEP_EVIDENCE = re.compile(r"^evidence: gate passed \d{4}-\d{2}-\d{2} at tree [0-9a-f]{12} "
                           r"\((operator step, )?driver-verified\)$", re.M)


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def base_env(work: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("AGENT_CMD") and k != "LOCAL_AGENT_CMD"}
    env.update(RALPH_WORK=str(work), AGENT_CMD=f"bash {FAKE}", RALPH_AGENT="claude", FAKE_SLEEP="0", SLEEP_SECS="0",
               GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@example.com")
    return env


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


class Scratch:
    """One scratch repository with one plan for each case, and a way to start one driver."""

    def __init__(self, driver: str, tmp: Path):
        self.driver, self.tmp = driver, tmp
        self.repo, self.work = tmp / "demo", tmp / "work"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        self.cases = []

    def plan(self, name, step, gate, extra="", loop=""):
        d = self.repo / "plans" / name
        (d / "steps").mkdir(parents=True)
        (d / "goal.md").write_text("# goal\n")
        (d / "plan.md").write_text('---\ngist: "Read me when: test"\n---\n# plan\n')
        (d / "loop.yaml").write_text("max_attempts: 1\ngate_shell: bash\n" + loop)
        (d / "steps" / f"{step}.md").write_text(
            f"---\nid: {step}\nstatus: pending\ndepends_on: []\ntouches:\n  - {step}.out\nlane: none\n"
            f"gate: {gate}\n{extra}---\n# {step}\n")

    def commit(self):
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "plans")

    def command(self, plan, *flags):
        if self.driver == "bash":
            return [str(HERE / "ralph-looper"), "--repo", str(self.repo), "--plan", plan, *flags]
        flags = [("-" + f[2:].title().replace("-", "")) if f.startswith("--") else f for f in flags]
        return ["pwsh", "-NoProfile", "-File", str(HERE / "ralph-looper.ps1"), "-Repo", str(self.repo),
                "-Plan", plan, *flags]

    def run(self, plan, *flags, env=None, timeout=300):
        e = base_env(self.work)
        e.update(env or {})
        r = subprocess.run(self.command(plan, *flags), capture_output=True, text=True, env=e, timeout=timeout)
        return r

    def plan_work(self, plan) -> Path:
        return self.work / "demo" / plan

    def records(self, plan) -> list:
        f = self.plan_work(plan) / "evidence.jsonl"
        return [json.loads(x) for x in f.read_text().splitlines() if x.strip()] if f.exists() else []

    def ledger(self, plan) -> list:
        f = self.plan_work(plan) / "ledger.jsonl"
        return [json.loads(x) for x in f.read_text().splitlines() if x.strip()] if f.exists() else []

    def step_text(self, plan, step) -> str:
        return git(self.repo, "show", f"plan/{plan}:plans/{plan}/steps/{step}.md")

    def output(self, plan) -> str:
        f = self.plan_work(plan) / "driver.out"
        return f.read_text() if f.exists() else ""


def common(rec, plan, step, gate):
    check(rec["kind"] == "gate" and rec["level"] == "focused", f"kind or level wrong: {rec}")
    check(rec["step"] == step and rec["plan"] == plan, f"step or plan wrong: {rec}")
    check(rec["command_digest"] == hashlib.sha256(gate.encode()).hexdigest(), f"gate digest wrong: {rec}")
    check(re.fullmatch(r"[0-9a-f]{40}", rec["tree"]) and re.fullmatch(r"[0-9a-f]{40}", rec["commit"]),
          f"tree or commit wrong: {rec}")
    cmd = rec["commands"]
    check(len(cmd) == 1 and isinstance(cmd[0]["ms"], int) and cmd[0]["ms"] >= 0, f"command time wrong: {rec}")
    cond = rec["conditions"]
    check(isinstance(cond["peers"], list) and cond["platform"] and "load1" in cond and cond["exclusive"] is False,
          f"conditions wrong: {rec}")
    check(rec["schema"] == 1 and rec["ts"], f"schema or time missing: {rec}")
    text = json.dumps(rec)
    check(str(HERE) not in text and "/tmp" not in text, f"a record has a path: {rec}")


def case_pass(s: Scratch):
    gate = "test -f 01-p.out"
    r = s.run("pass")
    check(r.returncode == 0, f"pass exit {r.returncode}\n{r.stdout}{r.stderr}")
    recs = s.records("pass")
    check(len(recs) == 1, f"pass: expected 1 record, got {len(recs)}")
    rec = recs[0]
    common(rec, "pass", "01-p", gate)
    check(rec["result"] == "pass" and rec["exact"] is True and rec["commands"][0]["exit"] == 0
          and rec["commands"][0]["timeout"] is False and "paths" not in rec, f"pass record wrong: {rec}")
    text = s.step_text("pass", "01-p")
    m = STEP_EVIDENCE.search(text)
    check(m and "operator" not in m.group(0), f"step evidence wrong:\n{text}")
    check(re.search(r"at tree (\w{12})", m.group(0)).group(1) == rec["tree"][:12], "step evidence names another tree")
    led = s.ledger("pass")
    starts = [x for x in led if x.get("kind") == "start"]
    gates = [x for x in led if x.get("kind") == "gate"]
    outs = [x for x in led if x.get("kind") == "outcome"]
    check(len(starts) == len(gates) == len(outs) == 1, f"ledger lines wrong: {led}")
    check(rec["attempt_id"] == starts[0]["attempt_id"], "the record has another attempt identity")
    check(isinstance(gates[0].get("gate_ms"), int) and gates[0]["gate_ms"] == outs[0]["gate_ms"] == rec["commands"][0]["ms"],
          f"gate time wrong: {gates[0]} {outs[0]}")
    check("EVIDENCE NOT EXACT" not in s.output("pass"), "an exact record must not warn")
    # the report prints the gate time of the route
    rep = subprocess.run([sys.executable, "-I", str(HERE / "lib" / "report.py"), "--ledger",
                          str(s.plan_work("pass") / "ledger.jsonl"), "--format", "json"], capture_output=True, text=True)
    row = json.loads(rep.stdout)["rows"][0]
    check(row["gate_runs_timed"] == 1 and row["gate_seconds_total"] is not None, f"report has no gate time: {row}")
    # --evidence is read-only: no worker, no gate, no record, no new ledger line
    before = (len(s.records("pass")), len(s.ledger("pass")), (s.plan_work("pass") / "evidence.jsonl").stat().st_mtime_ns)
    ev = s.run("pass", "--evidence", env={"FAKE_LOG": str(s.tmp / "evidence.calls")})
    check(ev.returncode == 1 and "verdict missing" in ev.stdout and "NOT ACCEPTED" in ev.stdout,
          f"--evidence output wrong (exit {ev.returncode}):\n{ev.stdout}{ev.stderr}")
    check(not (s.tmp / "evidence.calls").exists(), "--evidence started a worker")
    after = (len(s.records("pass")), len(s.ledger("pass")), (s.plan_work("pass") / "evidence.jsonl").stat().st_mtime_ns)
    check(before == after, "--evidence wrote a record or a ledger line")


def case_failed(s: Scratch):
    r = s.run("failed", env={"FAKE_MODE": "nowrite"})
    check(r.returncode == 11, f"failed exit {r.returncode}\n{r.stdout}{r.stderr}")
    recs = s.records("failed")
    check(len(recs) == 1, f"failed: expected 1 record, got {len(recs)}")
    common(recs[0], "failed", "01-f", "test -f 01-f.out")
    check(recs[0]["result"] == "fail" and recs[0]["commands"][0]["exit"] == 1 and recs[0]["exact"] is True,
          f"failed record wrong: {recs[0]}")
    check(not STEP_EVIDENCE.search(s.step_text("failed", "01-f")), "a failed gate wrote step evidence")


def case_timeout(s: Scratch):
    r = s.run("timeout")
    check(r.returncode == 11, f"timeout exit {r.returncode}\n{r.stdout}{r.stderr}")
    recs = s.records("timeout")
    check(len(recs) == 1, f"timeout: expected 1 record, got {len(recs)}")
    check(recs[0]["result"] == "timeout" and recs[0]["commands"][0]["timeout"] is True, f"timeout record wrong: {recs[0]}")
    check(recs[0]["commands"][0]["exit"] == 124, f"timeout exit code wrong: {recs[0]}")


def case_change(s: Scratch):
    r = s.run("change")
    check(r.returncode == 0, f"change exit {r.returncode}\n{r.stdout}{r.stderr}")
    recs = s.records("change")
    check(len(recs) == 1, f"change: expected 1 record, got {len(recs)}")
    check(recs[0]["result"] == "pass" and recs[0]["exact"] is False and "01-c.out" in recs[0]["paths"],
          f"change record wrong: {recs[0]}")
    check("EVIDENCE NOT EXACT: 01-c.out" in s.output("change"), "the result line does not report the change")
    check(STEP_EVIDENCE.search(s.step_text("change", "01-c")), "the step evidence must stay in the new form")
    # the attempt is not failed for this
    check(s.step_text("change", "01-c").count("status: done") == 1, "an inexact record must not fail the attempt")


def case_script(s: Scratch):
    r = s.run("script", env={"FAKE_LOG": str(s.tmp / "script.calls")})
    check(r.returncode == 0, f"script exit {r.returncode}\n{r.stdout}{r.stderr}")
    check(not (s.tmp / "script.calls").exists(), "a script step called the agent")
    recs = s.records("script")
    check(len(recs) == 1, f"script: expected 1 record, got {len(recs)}")
    common(recs[0], "script", "01-s", "test -f 01-s.out")
    check(recs[0]["result"] == "pass" and recs[0]["exact"] is True and recs[0]["route"] == "script", f"script record: {recs[0]}")


def case_operator(s: Scratch):
    marker = s.tmp / "operator-marker"
    r = s.run("operator")
    check(r.returncode == 12, f"operator exit {r.returncode}\n{r.stdout}{r.stderr}")
    recs = s.records("operator")
    check(len(recs) == 1 and recs[0]["result"] == "fail", f"operator wait: expected 1 fail record: {recs}")
    common(recs[0], "operator", "01-o", f"test -f {marker}")
    marker.write_text("done\n")
    r = s.run("operator")
    check(r.returncode == 0, f"operator second exit {r.returncode}\n{r.stdout}{r.stderr}")
    recs = s.records("operator")
    check([x["result"] for x in recs] == ["fail", "pass"], f"operator records wrong: {recs}")
    check(recs[1]["exact"] is True and recs[1]["route"] == "operator", f"operator pass record wrong: {recs[1]}")
    check(re.search(r"^evidence: gate passed \d{4}-\d{2}-\d{2} at tree [0-9a-f]{12} \(operator step, driver-verified\)$",
                    s.step_text("operator", "01-o"), re.M), "operator step evidence wrong")


def case_kill(s: Scratch):
    log = s.tmp / "kill.calls"
    env = base_env(s.work)
    env.update(FAKE_SLEEP="60", FAKE_LOG=str(log))
    proc = subprocess.Popen(s.command("kill"), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            start_new_session=True)
    deadline = time.time() + 60
    while time.time() < deadline and not log.exists():
        time.sleep(0.2)
    check(log.exists(), "the fake agent did not start")
    time.sleep(0.5)
    os.killpg(proc.pid, signal.SIGKILL)
    proc.wait()
    time.sleep(1)
    check(not s.records("kill"), "a killed attempt wrote a record")
    r = s.run("kill")
    check(r.returncode == 0, f"restart exit {r.returncode}\n{r.stdout}{r.stderr}")
    recs = s.records("kill")
    check(len(recs) == 1 and recs[0]["result"] == "pass", f"restart: expected 1 pass record: {recs}")
    starts = [x for x in s.ledger("kill") if x.get("kind") == "start"]
    check(len(starts) == 2 and recs[0]["attempt_id"] == starts[1]["attempt_id"], "the record has the wrong attempt identity")


def capability(s: Scratch):
    r = subprocess.run(s.command("pass", "--capabilities"), capture_output=True, text=True)
    check("evidence-records" in r.stdout.split(), f"capability missing: {r.stdout}")


def run_driver(driver: str) -> None:
    tmp = Path(tempfile.mkdtemp(prefix="evidence-test-"))
    try:
        s = Scratch(driver, tmp)
        marker = tmp / "operator-marker"
        s.plan("pass", "01-p", "test -f 01-p.out")
        s.plan("failed", "01-f", "test -f 01-f.out")
        s.plan("timeout", "01-t", "sleep 20", loop="gate_timeout_minutes: 0.02\n")
        s.plan("change", "01-c", "echo changed >> 01-c.out", )
        s.plan("script", "01-s", "test -f 01-s.out", extra="agent: script\nrun: echo made by script > 01-s.out\n")
        s.plan("operator", "01-o", f"test -f {marker}", extra="agent: operator\n")
        s.plan("kill", "01-k", "test -f 01-k.out")
        s.commit()
        for case in (case_pass, case_failed, case_timeout, case_change, case_script, case_operator, case_kill, capability):
            print(f"  [{driver}] {case.__name__}")
            case(s)
        print(f"PASS ({driver})")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--driver", choices=("bash", "pwsh", "both"), default="both")
    a = ap.parse_args()
    drivers = ["bash", "pwsh"] if a.driver == "both" else [a.driver]
    for d in drivers:
        if d == "pwsh" and not shutil.which("pwsh"):
            print("PowerShell cases NOT RUN: pwsh not installed")
            continue
        run_driver(d)
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Run me when: I changed the regression checkpoints, the acceptance run or --check in ralph-looper, ralph-looper.ps1 or
lib/checkpoint.py.

Tests that both drivers run regression checkpoints between batches, accept the plan head with the full level, and run
`--check` (design: plans/archive/test-scheduling/design.md, "The schedule"). Scratch repositories, a fake agent, no model, no
network. The level commands (`bash lvl.sh R` and `bash lvl.sh F`) append one word to a counter file: `R<n>` for the
regression level on a tree with n merged steps, and `F` for the full level. A step that breaks the plan head writes
`broken.flag`. The cases:

  due                  the decision of lib/checkpoint.py without a driver
  every 0, 1 and 4     the regression runs of a plan of 3 or 4 steps (0: none, 1: after each merge, 4: one)
  break first/middle/last
                       a break at the first, a middle and the last merge of a batch of 4: exit 13, the first failing merge
                       named, runs oldest first and stopped at the first failure, no worker, no attempt
  restart and repair   a restart checks again and fails again; a repair step that the orchestrator adds runs, then a pass
  acceptance           full level once, a fresh record (no second run), a new commit on the plan branch (stale, runs again)
  acceptance failure   ACCEPTANCE FAILED, exit 13
  no declaration       today's behavior: exit 0, one notice, no checkpoint, no acceptance
  kill -9              a kill during a checkpoint frees the lock, writes no record, and the restart runs it again
  --check              a manual record, exit 0 or 13, no worker; no declaration: exit 11; bad level: exit 2
  capability           `checkpoints`

Usage: test_checkpoint.py [--driver bash|pwsh|both]
Needs git, bash, flock, python3 and, for the PowerShell driver, pwsh. Costs no tokens."""
import argparse
import fcntl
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
sys.path.insert(0, str(HERE / "lib"))
sys.path.insert(0, str(HERE / "tests"))
import checkpoint  # noqa: E402
from test_escalation import Scratch, check, git  # noqa: E402

os.environ.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t",
                  GIT_COMMITTER_EMAIL="t@example.com")

AGENT = r"""#!/usr/bin/env bash
cat > /dev/null
echo "$RALPH_STEP" >> "$CASE_DIR/launches"
echo "done by fake agent" > "$RALPH_STEP.out"
if [ "$RALPH_STEP" = "${CASE_BREAK:-}" ]; then echo x > broken.flag; fi
if [ "$RALPH_STEP" = "${CASE_REPAIR:-}" ]; then rm -f broken.flag; fi
git add -A && git commit -q -m "fake: ${RALPH_STEP}"
printf '{"result":"STEP-RESULT: %s done","total_cost_usd":0.01,"num_turns":1,"usage":{"input_tokens":1,"output_tokens":1}}\n' "$RALPH_STEP"
"""

LEVEL_SCRIPT = r"""#!/usr/bin/env bash
COUNT="__COUNT__"; HOLD="__HOLD__"
case "$1" in
  R) echo "R$(ls *.out | wc -l | tr -d ' ')" >> "$COUNT"; [ -e "$HOLD" ] && sleep 8; test ! -e broken.flag ;;
  F) echo F >> "$COUNT"; test ! -e broken.flag ;;
esac
"""

DECLARATION = ('schema_version = 1\n\n[levels.regression]\ncommands = ["bash lvl.sh R"]\ntimeout_minutes = 1\n\n'
               '[levels.full]\ncommands = ["bash lvl.sh F"]\ntimeout_minutes = 1\nids = "lines:ids.txt"\n')


def make(driver, base: Path, name, steps, every=0, declared=True) -> Scratch:
    tmp = base / name
    tmp.mkdir()
    s = Scratch(driver, tmp, with_declaration=declared, text=DECLARATION if declared else "")
    s.agent.write_text(AGENT)
    s.hold = tmp / "hold"
    (s.repo / "lvl.sh").write_text(LEVEL_SCRIPT.replace("__COUNT__", str(s.count)).replace("__HOLD__", str(s.hold)))
    s.plan(name, steps, touches=["broken.flag"], loop=f"regression_every: {every}\n")
    s.commit()
    s.name = name
    return s


def env_for(s, extra=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("AGENT_CMD") and k != "LOCAL_AGENT_CMD"}
    env.update(RALPH_WORK=str(s.work), AGENT_CMD=f"bash {s.agent}", RALPH_AGENT="claude", SLEEP_SECS="0",
               CASE_DIR=str(s.case))
    env.update(extra or {})
    return env


def reset(s):
    for f in ("launches", "levels.count"):
        (s.case / f).unlink(missing_ok=True)
    for f in s.case.glob("launch-*"):
        f.unlink()


def drive(s, *flags, extra=None, timeout=600):
    return subprocess.run(s.command(s.name, *flags), capture_output=True, text=True, env=env_for(s, extra),
                          timeout=timeout)


def records(s, kind=None, role=None):
    out = s.jsonl(s.name, "evidence.jsonl")
    return [r for r in out if (kind is None or r["kind"] == kind) and (role is None or r.get("role") == role)]


def orchestrator_commit(s, files: dict, message: str):
    """Commit files on the plan branch, as an orchestrator does, in the plan worktree of the driver."""
    wt = s.plan_work(s.name) / "worktrees" / "_plan"
    for rel, text in files.items():
        (wt / rel).parent.mkdir(parents=True, exist_ok=True)
        (wt / rel).write_text(text)
    git(wt, "add", "-A")
    git(wt, "commit", "-q", "-m", message)


def expect(r, code, desc):
    check(r.returncode == code, f"{desc}: exit {r.returncode}, expected {code}\n{r.stdout}{r.stderr}")


def case_due():
    check(checkpoint.due(0, 0, False) == "" and checkpoint.due(9, 0, False) == "", "every 0: due by count")
    check(checkpoint.due(3, 4, False) == "" and checkpoint.due(4, 4, False) and checkpoint.due(5, 4, False),
          "every 4: wrong decision")
    check(checkpoint.due(1, 1, False), "every 1: not due after one merge")
    check(checkpoint.due(1, 0, True), "a merged step beside batch peers does not ask for a checkpoint")
    check(checkpoint.due(0, 4, False) == "", "nothing merged is not due")


def case_every(driver, base):
    s = make(driver, base, "every0", ["01-a", "02-b", "03-c"], every=0)
    r = drive(s)
    expect(r, 0, "every 0")
    check(s.levels_run() == ["F"], f"every 0: level runs {s.levels_run()}, expected only the acceptance run")
    check(not records(s, "checkpoint"), "every 0: a checkpoint record exists")
    acc = records(s, "acceptance")
    check(len(acc) == 1 and acc[0]["level"] == "full" and acc[0]["result"] == "pass" and acc[0]["exact"] is True
          and acc[0]["ids"] and acc[0]["ids"]["passed"] == 3 and acc[0]["step"] is None, f"acceptance record: {acc}")
    check(re.search(r"ACCEPTED: full at [0-9a-f]{12} tree [0-9a-f]{12}", r.stdout), f"no ACCEPTED line\n{r.stdout}")
    s = make(driver, base, "every1", ["01-a", "02-b", "03-c"], every=1)
    r = drive(s)
    expect(r, 0, "every 1")
    check(s.levels_run() == ["R1", "R2", "R3", "F"], f"every 1: level runs {s.levels_run()}")
    cp = records(s, "checkpoint")
    check(len(cp) == 3 and all(x["level"] == "regression" and x["result"] == "pass" and x["role"] == "head"
                               for x in cp), f"every 1: records {cp}")
    s = make(driver, base, "every4", ["01-a", "02-b", "03-c", "04-d"], every=4)
    r = drive(s)
    expect(r, 0, "every 4")
    check(s.levels_run() == ["R4", "F"], f"every 4: level runs {s.levels_run()}")
    s = make(driver, base, "every4short", ["01-a", "02-b", "03-c"], every=4)
    r = drive(s)
    expect(r, 0, "every 4, 3 steps")
    check(s.levels_run() == ["F"], f"every 4, 3 steps: level runs {s.levels_run()}")


def case_break(driver, base):
    steps = ["01-a", "02-b", "03-c", "04-d"]
    want = {"01-a": ["R4", "R1"], "02-b": ["R4", "R1", "R2"], "04-d": ["R4", "R1", "R2", "R3"]}
    for broken, runs in want.items():
        s = make(driver, base, f"break{broken[:2]}", steps, every=4)
        r = drive(s, extra={"CASE_BREAK": broken})
        expect(r, 13, f"break at {broken}")
        check(s.levels_run() == runs, f"break at {broken}: level runs {s.levels_run()}, expected {runs}")
        m = re.search(r"CHECKPOINT FAILED: regression at ([0-9a-f]{12}); first failing merge: (\S+) ([0-9a-f]{12}); "
                      r"log: (logs/checkpoint-regression-[0-9a-f]{12}\.out)", r.stdout)
        check(m and m.group(2) == broken, f"break at {broken}: wrong failure line\n{r.stdout}")
        check((s.plan_work(s.name) / m.group(4)).is_file(), f"break at {broken}: log file missing")
        check(s.launches() == 4, f"break at {broken}: {s.launches()} worker launches, expected 4")
        check(not list((s.plan_work(s.name) / "attempts").iterdir()), f"break at {broken}: an attempt was counted")
        for sid in steps:
            check("status: done" in s.merged(s.name, f"plans/{s.name}/steps/{sid}.md"), f"{sid} is not done")
        head = records(s, "checkpoint", "head")
        check(len(head) == 1 and head[0]["result"] == "fail", f"break at {broken}: head record {head}")
        check(len(records(s, "checkpoint", "bisect")) == len(runs) - 1, f"break at {broken}: bisect records")
        check("ACCEPTED: " not in r.stdout and not records(s, "acceptance"), f"break at {broken}: acceptance ran")


def case_repair(driver, base):
    steps = ["01-a", "02-b", "03-c", "04-d"]
    s = make(driver, base, "repair", steps, every=4)
    r = drive(s, extra={"CASE_BREAK": "02-b"})
    expect(r, 13, "repair: first run")
    check(s.launches() == 4, "repair: workers in the first run")
    reset(s)
    r = drive(s)   # a restart checks again, with the same head: it fails again and starts no worker
    expect(r, 13, "repair: restart")
    check(s.launches() == 0 and s.levels_run()[0] == "R4", f"repair: restart {s.launches()} {s.levels_run()}")
    check("first failing merge: 02-b" in r.stdout, f"repair: restart names the wrong merge\n{r.stdout}")
    fix = (f"---\nid: 05-fix\nstatus: pending\ndepends_on: [04-d]\ntouches:\n  - 05-fix.out\n  - broken.flag\n"
           f"lane: none\ngate: test -f 05-fix.out\n---\n# fix\n")
    orchestrator_commit(s, {f"plans/{s.name}/steps/05-fix.md": fix}, "plan: add the repair step (orchestrator)")
    reset(s)
    r = drive(s, extra={"CASE_REPAIR": "05-fix"})
    expect(r, 0, "repair: after the repair step")
    check(s.launches() == 1 and s.levels_run() == ["R5", "F"], f"repair: {s.launches()} launches, {s.levels_run()}")
    check("status: done" in s.merged(s.name, f"plans/{s.name}/steps/05-fix.md"), "repair: step not done")
    check([x["result"] for x in records(s, "checkpoint", "head")] == ["fail", "fail", "pass"], "repair: records")


def case_acceptance(driver, base):
    s = make(driver, base, "accept", ["01-a", "02-b"])
    r = drive(s)
    expect(r, 0, "acceptance: first run")
    check(s.levels_run() == ["F"], f"acceptance: {s.levels_run()}")
    reset(s)
    r = drive(s)
    expect(r, 0, "acceptance: fresh record")
    check(s.levels_run() == [] and s.launches() == 0, f"acceptance: the level ran again {s.levels_run()}")
    check("ACCEPTED: full at" in r.stdout and len(records(s, "acceptance")) == 1, "acceptance: second run")
    orchestrator_commit(s, {"notes.txt": "a new commit on the plan branch\n"}, "plan: a note (orchestrator)")
    reset(s)
    r = drive(s)
    expect(r, 0, "acceptance: stale record")
    check(s.levels_run() == ["F"] and len(records(s, "acceptance")) == 2, f"acceptance: stale {s.levels_run()}")
    s = make(driver, base, "acceptfail", ["01-a"])
    r = drive(s, extra={"CASE_BREAK": "01-a"})
    expect(r, 13, "acceptance failure")
    check(re.search(r"ACCEPTANCE FAILED: full at [0-9a-f]{12}.*log: logs/checkpoint-full-", r.stdout), r.stdout)
    acc = records(s, "acceptance")
    check(len(acc) == 1 and acc[0]["result"] == "fail", f"acceptance failure: {acc}")


def case_no_declaration(driver, base):
    s = make(driver, base, "nodecl", ["01-a", "02-b"], every=1, declared=False)
    r = drive(s)
    expect(r, 0, "no declaration")
    check(s.levels_run() == [] and not records(s, "checkpoint") and not records(s, "acceptance"),
          "no declaration: a level ran")
    check(r.stdout.count("levels: NOTICE: no test-levels.toml") == 1 and "ACCEPTED: " not in r.stdout,
          f"no declaration: the notice\n{r.stdout}")
    r = drive(s, "--check", "full")
    expect(r, 11, "no declaration: --check")


def case_kill(driver, base):
    s = make(driver, base, "kill", ["01-a"], every=1)
    s.hold.write_text("hold\n")
    log = open(base / "kill.log", "w")
    p = subprocess.Popen(s.command(s.name), env=env_for(s), stdout=log, stderr=subprocess.STDOUT,
                         start_new_session=True)
    end = time.time() + 120
    while time.time() < end and s.levels_run() != ["R1"]:
        time.sleep(0.2)
    check(s.levels_run() == ["R1"], "kill: the checkpoint did not start")
    os.killpg(p.pid, signal.SIGKILL)
    p.wait()
    log.close()
    fd = os.open(s.plan_work(s.name) / ".lock", os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise AssertionError("kill: the driver lock is still held")
    finally:
        os.close(fd)
    check(not records(s, "checkpoint"), "kill: a record exists for the killed checkpoint")
    s.hold.unlink()
    reset(s)
    r = drive(s)
    expect(r, 0, "kill: restart")
    check(s.levels_run() == ["R1", "F"], f"kill: restart level runs {s.levels_run()}")
    check(len(records(s, "checkpoint")) == 1 and records(s, "checkpoint")[0]["result"] == "pass", "kill: records")
    check(not (s.plan_work(s.name) / "checkpoint" / "tree").exists(), "kill: the worktree is still there")
    check("checkpoint/tree" not in git(s.repo, "worktree", "list"), "kill: a registered worktree is left")


def case_check(driver, base):
    s = make(driver, base, "manual", ["01-a", "02-b"])
    r = drive(s)
    expect(r, 0, "check: plan")
    reset(s)
    r = drive(s, "--check", "regression")
    expect(r, 0, "check regression")
    check(s.levels_run() == ["R2"] and s.launches() == 0, f"check regression: {s.levels_run()}")
    check(re.search(r"CHECK PASSED: regression at [0-9a-f]{12} tree [0-9a-f]{12}", r.stdout), r.stdout)
    man = records(s, "manual")
    check(len(man) == 1 and man[0]["level"] == "regression" and man[0]["result"] == "pass", f"manual: {man}")
    orchestrator_commit(s, {"broken.flag": "x\n"}, "plan: break the head (orchestrator)")
    reset(s)
    r = drive(s, "--check", "full")
    expect(r, 13, "check full on a broken head")
    check(s.levels_run() == ["F"] and re.search(r"CHECK FAILED: full at [0-9a-f]{12}; log: logs/", r.stdout), r.stdout)
    check(records(s, "manual")[-1]["result"] == "fail", "check: the failure is not recorded")
    r = drive(s, "--check", "nonsense")
    expect(r, 2, "check: bad level")
    r = subprocess.run(s.command(s.name, "--capabilities"), capture_output=True, text=True)
    check("checkpoints" in r.stdout.split(), f"capability missing: {r.stdout}")


def run_driver(driver):
    with tempfile.TemporaryDirectory(prefix="checkpoint-test-") as tmp:
        base = Path(tmp)
        for case in (case_every, case_break, case_repair, case_acceptance, case_no_declaration, case_kill, case_check):
            case(driver, base)
            print(f"ok {driver}: {case.__name__}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--driver", choices=("bash", "pwsh", "both"), default="both")
    a = ap.parse_args()
    case_due()
    print("ok: case_due")
    for d in (["bash", "pwsh"] if a.driver == "both" else [a.driver]):
        if d == "pwsh" and not shutil.which("pwsh"):
            print("PowerShell cases NOT RUN: pwsh not installed")
            continue
        run_driver(d)
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Execute the copyable examples of docs/orchestration.md in a temporary checkout.

Run: python3 tests/test_runbook.py
The guide is the only source of the example commands and of the expected output:
    <!-- run: NAME [exit=N] -->  before a ```bash block: run it (default exit code 0).
    <!-- expect: NAME -->        before a ```text block: each line occurs in the output, in this order.
The block `env` comes before each other block. Uses scratch repositories and script steps. Costs no tokens.
Needs git, bash, flock and python3. Set RUNBOOK_VERBOSE=1 to print each command output.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
GUIDE = HERE / "docs" / "orchestration.md"
BLOCK = re.compile(r"^<!-- (run|expect): ([\w-]+)(?: exit=(\d+))? -->\n```(\w+)\n(.*?)^```$", re.M | re.S)


def blocks() -> tuple[dict[str, tuple[int, str]], dict[str, list[str]]]:
    runs: dict[str, tuple[int, str]] = {}
    expects: dict[str, list[str]] = {}
    for kind, name, code, language, body in BLOCK.findall(GUIDE.read_text(encoding="utf-8")):
        target = runs if kind == "run" else expects
        assert name not in target, f"duplicate block {kind}: {name}"
        assert language == ("bash" if kind == "run" else "text"), f"block {name} has language {language}"
        if kind == "run":
            runs[name] = (int(code or 0), body)
        else:
            expects[name] = [line.strip() for line in body.splitlines() if line.strip()]
    return runs, expects


class Runbook(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.tmp = Path(tmp.name)
        cls.runner = cls.tmp / "runner"
        # An inherited override can start a real agent or change a limit.
        drop = ("AGENT_CMD", "RALPH_", "GIT_", "MAX_", "OPENAI_", "ANTHROPIC_", "AZURE_", "AWS_", "GH_", "GITHUB_", "CLAUDE_", "CODEX_", "COPILOT_")
        names = ("LOCAL_AGENT_CMD", "STEP_TIMEOUT_MIN", "GATE_TIMEOUT_MIN")
        cls.env = {k: v for k, v in os.environ.items()
                   if not k.startswith(drop) and k not in names
                   and not re.search(r"(?:TOKEN|SECRET|PASSWORD|API_KEY|CREDENTIAL)", k, re.I)}
        cls.env.update(RALPH_WORK=str(cls.tmp / "work"), SLEEP_SECS="0",
                       GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
                       GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")
        # The temporary checkout has the files of this working tree, also uncommitted ones.
        listing = subprocess.run(["git", "-C", str(HERE), "ls-files", "-z", "--cached", "--others",
                                  "--exclude-standard"], capture_output=True, check=True).stdout.decode()
        for name in filter(None, listing.split("\0")):
            if (HERE / name).is_file():
                target = cls.runner / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(HERE / name, target)
        for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", "copy"]):
            subprocess.run(["git", "-C", str(cls.runner), *args], env=cls.env, check=True)
        cls.runs, cls.expects = blocks()

    def run_block(self, name: str, driver: str = "bash") -> str:
        code, body = self.runs[name]
        if driver == "pwsh":
            body = body.replace("./ralph-looper --repo", "pwsh -NoProfile -File ./ralph-looper.ps1 -Repo")
            for bash, powershell in (("--plan", "-Plan"), ("--jobs", "-Jobs"),
                                     ("--max-iterations", "-MaxIterations"),
                                     ("--reconcile", "-Reconcile"), ("--plan-head", "-PlanHead"),
                                     ("--reason", "-Reason"), ("--verify-only", "-VerifyOnly")):
                body = re.sub(re.escape(bash) + r"(?![\w-])", powershell, body)
        script = "set -e\n" + self.runs["env"][1] + body
        run = subprocess.run(["bash", "-c", script], cwd=self.runner, env=self.env, stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=300)
        if os.environ.get("RUNBOOK_VERBOSE"):
            print(f"\n=== {name} (exit {run.returncode}) ===\n{run.stdout}")
        self.assertEqual(run.returncode, code, f"block {name}:\n{run.stdout}")
        rest = run.stdout
        for text in self.expects.get(name, []):
            self.assertIn(text, rest, f"block {name}, expected in order:\n{run.stdout}")
            rest = rest[rest.index(text) + len(text):]
        return run.stdout

    def launches(self, step: str) -> int:
        ledger = self.tmp / "work/parallel-demo/parallel-plan/ledger.jsonl"
        records = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines()]
        return sum(1 for r in records if r.get("step") == step and r.get("kind") == "start")

    def status(self, step: str) -> str:
        run = subprocess.run(["git", "-C", str(self.tmp / "parallel-demo"), "show",
                              f"plan/parallel-plan:plans/parallel-plan/steps/{step}.md"],
                             env=self.env, capture_output=True, text=True, check=True)
        return re.search(r"^status: (\w+)$", run.stdout, re.M)[1]

    def test_each_block_is_used(self) -> None:
        used = {"env", "trace", "setup", "launch", "evidence", "amend", "validate", "early", "resume",
                "reconcile", "finish", "wait-setup", "wait-launch", "wait-resume",
                "ckpt-setup", "ckpt-launch", "ckpt-repair", "ckpt-finish"}
        self.assertEqual(set(self.runs), used)
        self.assertLessEqual(set(self.expects), used)

    def test_planner_finds_the_source(self) -> None:
        self.run_block("trace")

    def test_review_repair_replay(self) -> None:
        driver = os.environ.get("RUNBOOK_DRIVER", "bash")
        self.assertIn(driver, ("bash", "pwsh"))
        if driver == "pwsh":
            self.assertIsNotNone(shutil.which("pwsh"), "RUNBOOK_DRIVER=pwsh requires PowerShell 7")
        # This test also runs alone; isolate its scratch paths from other examples.
        shutil.rmtree(self.tmp / "parallel-demo", ignore_errors=True)
        shutil.rmtree(self.tmp / "work/parallel-demo", ignore_errors=True)
        self.run_block("setup")
        self.run_block("launch", driver)
        self.assertEqual((self.status("04-close"), self.launches("04-close")), ("blocked", 1))
        failure = self.run_block("evidence")
        self.assertTrue(failure.rstrip().endswith("0"))
        plan = self.tmp / "work/parallel-demo/parallel-plan/worktrees/_plan"
        def git(*args: str) -> str:
            return subprocess.check_output(["git", "-C", str(plan), *args], env=self.env, text=True).strip()
        base = git("rev-parse", "main")
        head = git("rev-parse", "HEAD")
        record = self.tmp / "review.json"
        event = self.tmp / "event.json"
        def call(command: str, data=None, code=0, candidate=head):
            args = ["python3", str(self.runner / "lib/review_cycle.py"), command, str(record)]
            if data is not None:
                event.write_text(json.dumps(data), encoding="utf-8")
                args += ["--input", str(event)]
            if command == "status":
                args += ["--base", base, "--head", candidate]
            result = subprocess.run(args, env=self.env, text=True, capture_output=True, check=False)
            self.assertEqual(result.returncode, code, result.stdout + result.stderr)
            return json.loads(result.stdout or result.stderr)
        # Validate what a fresh reviewer receives, before invoking the controller.
        def validate_packet(packet):
            missing = [key for key in ("base", "head", "rules", "contract", "files", "checks") if not packet.get(key)]
            return "missing reviewer inputs: " + ", ".join(missing) if missing else "complete"
        def reviewer_inputs(revision):
            files = ("plans/parallel-plan/src/web.csv", "plans/parallel-plan/steps/04-close.md")
            return {"base": base, "head": revision, "rules": git("show", f"{revision}:AGENTS.md"),
                    "contract": "web.help required", "files": {name: git("show", f"{revision}:{name}") for name in files},
                    "checks": ["closing gate"]}
        inputs = reviewer_inputs(head)
        self.assertEqual(validate_packet({k: v for k, v in inputs.items() if k not in ("rules", "head")}),
                         "missing reviewer inputs: head, rules")
        self.assertEqual(validate_packet(inputs), "complete")
        call("init", {"target": "plan:parallel-plan", "round_limit": 2, "budget": "0"})
        def reserve(launch, packet_inputs):
            call("reserve", {"launch_id": launch, "base": packet_inputs["base"], "head": packet_inputs["head"],
                             "contract": packet_inputs["contract"], "required_checks": packet_inputs["checks"], "bound": "0"})
        finding = {"id": "F1", "severity": "major", "requirement": "web.help route",
                   "location": "plans/parallel-plan/src/web.csv", "scenario": "build registry",
                   "consequence": "help route absent", "repair": "add route", "verification": "closing gate",
                   "evidence": "closing gate count 0"}
        def packet(packet_inputs, reviewer, findings, confirmations, check):
            self.assertEqual(validate_packet(packet_inputs), "complete")
            self.assertEqual(packet_inputs, reviewer_inputs(packet_inputs["head"]))
            return {"complete": True, "base": packet_inputs["base"], "head": packet_inputs["head"], "contract": packet_inputs["contract"],
                    "reviewer": reviewer, "findings_ref": "scratch gate output", "files": list(packet_inputs["files"]),
                    "paths": ["plans/parallel-plan/"], "checks": {"closing gate": check},
                    "remaining_risk": "none known", "findings": findings, "confirmations": confirmations}
        reserve("one", inputs)
        call("complete", {"launch_id": "one", "packet": packet(inputs, "fake-one", [finding], [], "fail"), "usage": "0"})
        call("decide", {"id": "F1", "decision": "accept", "reason": "reproduced", "evidence": "closing gate count 0"})
        self.run_block("amend")
        self.run_block("validate")
        self.run_block("early", driver)
        self.run_block("resume", driver)
        # The repair ran, but the stale closing step got no new worker.
        self.assertEqual((self.status("03b-help"), self.status("04-close")), ("done", "pending"))
        self.assertEqual(self.launches("04-close"), 1)
        intermediate = git("rev-parse", "HEAD")
        self.assertEqual(call("status", code=2, candidate=intermediate)["outcome"], "stale")
        self.run_block("reconcile", driver)
        self.run_block("finish", driver)
        self.assertEqual((self.status("04-close"), self.launches("04-close")), ("done", 1))
        repaired = git("rev-parse", "HEAD")
        self.assertNotEqual(intermediate, repaired)
        gate = subprocess.run(["bash", "-c", "python3 -I plans/parallel-plan/tools/registry.py build && grep -c web.help plans/parallel-plan/out/registry.json"], cwd=plan, env=self.env, text=True, capture_output=True)
        self.assertEqual((gate.returncode, gate.stdout.strip()), (0, "1"), gate.stderr)
        self.assertEqual(call("status", code=2, candidate=repaired)["outcome"], "stale")
        call("repair", {"id": "F1", "base": base, "head": repaired, "gate": "pass", "gate_evidence": "driver reconciled 04-close and passed closing gate; count 1"})
        # Each CLI call is a new process; this is the restart before round two.
        self.assertEqual(call("status", code=2, candidate=repaired)["outcome"], "stale")
        fresh_inputs = reviewer_inputs(repaired)
        self.assertNotEqual(inputs["files"], fresh_inputs["files"])
        reserve("two", fresh_inputs)
        repeat = packet(fresh_inputs, "fake-two", [finding], [], "pass")
        self.assertIn("reopening requires new evidence", call("complete", {"launch_id": "two", "packet": repeat, "usage": "0"}, code=1)["next_action"])
        fresh = packet(fresh_inputs, "fake-two", [], [{"id": "F1", "evidence": "driver closing gate count 1"}], "pass")
        call("complete", {"launch_id": "two", "packet": fresh, "usage": "0"})
        self.assertEqual(call("status", candidate=repaired)["outcome"], "ready")
        self.assertEqual(call("status", code=2, candidate=head)["outcome"], "stale")

    def test_other_work_continues_while_a_step_waits(self) -> None:
        for name in ("wait-setup", "wait-launch", "wait-resume"):
            self.run_block(name)

    def test_checkpoint_failure_repair_and_acceptance(self) -> None:
        shutil.rmtree(self.tmp / "ckpt-demo", ignore_errors=True)
        shutil.rmtree(self.tmp / "work/ckpt-demo", ignore_errors=True)
        self.run_block("ckpt-setup")
        self.run_block("ckpt-launch")
        out = self.run_block("ckpt-repair")
        self.assertIn("repair commit:", out)
        self.run_block("ckpt-finish")
        records = (self.tmp / "work/ckpt-demo/ckpt/evidence.jsonl").read_text(encoding="utf-8").splitlines()
        kinds = [(r.get("kind"), r.get("result")) for r in map(json.loads, records)]
        self.assertIn(("checkpoint", "fail"), kinds)
        self.assertIn(("acceptance", "pass"), kinds)

    def test_documented_options_exist_in_both_drivers(self) -> None:
        text = GUIDE.read_text(encoding="utf-8")
        bash = (HERE / "ralph-looper").read_text(encoding="utf-8")
        pwsh = (HERE / "ralph-looper.ps1").read_text(encoding="utf-8")
        params = pwsh[pwsh.index("param("):pwsh.index("$Checked")]
        rows = [line for line in text.splitlines() if line.startswith("|") and "ralph-looper" in line]
        self.assertTrue(rows)
        used_bash = set(re.findall(r"(?<![\w-])--[a-z][a-z-]*", " ".join(rows)))
        used_pwsh = set(re.findall(r"(?<![\w-])-([A-Z][A-Za-z]+)", " ".join(rows)))
        for option in used_bash:
            self.assertRegex(bash, re.escape(option) + r"[|)=]", option)
        for name in used_pwsh:
            self.assertRegex(params, rf"\${name}\b", name)


if __name__ == "__main__":
    unittest.main()

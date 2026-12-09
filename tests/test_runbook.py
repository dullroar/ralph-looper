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
        drop = ("AGENT_CMD", "RALPH_", "GIT_", "MAX_")
        names = ("LOCAL_AGENT_CMD", "STEP_TIMEOUT_MIN", "GATE_TIMEOUT_MIN")
        cls.env = {k: v for k, v in os.environ.items() if not k.startswith(drop) and k not in names}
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

    def run_block(self, name: str) -> str:
        code, body = self.runs[name]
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
                "reconcile", "finish", "wait-setup", "wait-launch", "wait-resume"}
        self.assertEqual(set(self.runs), used)
        self.assertLessEqual(set(self.expects), used)

    def test_planner_finds_the_source(self) -> None:
        self.run_block("trace")

    def test_defect_amendment_and_recovery(self) -> None:
        self.run_block("setup")
        self.run_block("launch")
        self.assertEqual((self.status("04-close"), self.launches("04-close")), ("pending", 1))
        for name in ("evidence", "amend", "validate", "early"):
            self.run_block(name)
        self.run_block("resume")
        # The closing step is stale: the repair ran, the closing step got no new worker.
        self.assertEqual((self.status("03b-help"), self.status("04-close")), ("done", "pending"))
        self.assertEqual(self.launches("04-close"), 1)
        self.run_block("reconcile")
        self.run_block("finish")
        self.assertEqual((self.status("04-close"), self.launches("04-close")), ("done", 1))

    def test_other_work_continues_while_a_step_waits(self) -> None:
        for name in ("wait-setup", "wait-launch", "wait-resume"):
            self.run_block(name)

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

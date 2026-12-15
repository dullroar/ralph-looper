#!/usr/bin/env python3
"""Compare the full level of test-levels.toml with the hosted workflow.

Run: python3 tests/test_levels_parity.py
Reads the workflow as text. Each run: command of the required jobs must be in the
full level, or start with a ci_only entry. The full level must have no command that
the workflow does not run. Costs no tokens.
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "lib"))
import levels  # noqa: E402

DECLARATION = HERE / "test-levels.toml"
AGGREGATE = "runner-tests"


def unquote(text: str) -> str:
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "'\"":
        return text[1:-1]
    return text


def split_jobs(workflow: str) -> dict[str, list[str]]:
    """Return the lines of each job, by job name."""
    jobs: dict[str, list[str]] = {}
    current = None
    in_jobs = False
    for line in workflow.splitlines():
        if re.match(r"^jobs:\s*$", line):
            in_jobs = True
            continue
        if not in_jobs:
            continue
        m = re.match(r"^  ([A-Za-z0-9_-]+):\s*$", line)
        if m:
            current = m.group(1)
            jobs[current] = []
        elif current is not None:
            jobs[current].append(line)
    return jobs


def required_jobs(jobs: dict[str, list[str]]) -> list[str]:
    for line in jobs.get(AGGREGATE, []):
        m = re.match(r"^    needs:\s*\[(.*)\]\s*$", line)
        if m:
            return [j.strip() for j in m.group(1).split(",") if j.strip()]
    raise ValueError(f"job {AGGREGATE} has no needs list")


def job_commands(lines: list[str]) -> list[str]:
    """Return the run: commands of one job. Env values that are plain text go in front."""
    groups: list[str] = []
    for line in lines:
        m = re.match(r"^\s+group:\s*\[(.*)\]\s*$", line)
        if m:
            groups = [g.strip() for g in m.group(1).split(",") if g.strip()]
    steps: list[list[str]] = []
    for line in lines:
        if line.startswith("      - "):
            steps.append([line])
        elif steps:
            steps[-1].append(line)
    commands: list[str] = []
    for step in steps:
        env: list[str] = []
        run = None
        in_env = False
        for line in step:
            text = re.sub(r"^      - ", "        ", line)
            m = re.match(r"^        (\w[\w-]*):\s*(.*)$", text)
            if m:
                in_env = m.group(1) == "env"
                if m.group(1) == "run":
                    run = unquote(m.group(2))
                continue
            m = re.match(r"^          (\w+):\s*(.*)$", text)
            if in_env and m and "${{" not in m.group(2):
                env.append(f"{m.group(1)}={unquote(m.group(2))}")
        if run is None:
            continue
        command = " ".join(env + [run])
        if "${{ matrix.group }}" in command:
            commands.extend(command.replace("${{ matrix.group }}", g) for g in groups)
        else:
            commands.append(command)
    return commands


def workflow_commands(workflow: str) -> list[str]:
    jobs = split_jobs(workflow)
    out: list[str] = []
    for name in required_jobs(jobs):
        if name not in jobs:
            raise ValueError(f"required job {name} is not in the workflow")
        out.extend(job_commands(jobs[name]))
    return out


def parity(data: dict, workflow: str) -> list[str]:
    """Return the differences between the full level and the workflow."""
    full = data["levels"]["full"]
    ci_only = full.get("ci_only", [])
    declared = set(full["commands"])
    ran = workflow_commands(workflow)
    errors = []
    for cmd in ran:
        if cmd not in declared and not any(cmd.startswith(p) for p in ci_only):
            errors.append(f"workflow runs a command that the full level lacks: {cmd}")
    for cmd in full["commands"]:
        if cmd not in ran:
            errors.append(f"full level has a command that the workflow does not run: {cmd}")
    return errors


class Parity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = levels.load(DECLARATION)
        cls.workflow_path = HERE / cls.data["levels"]["full"]["ci_workflow"]
        cls.workflow = cls.workflow_path.read_text(encoding="utf-8")

    def test_repository_files_agree(self):
        self.assertEqual(parity(self.data, self.workflow), [])

    def test_workflow_commands_are_found(self):
        ran = workflow_commands(self.workflow)
        self.assertIn("python3 scripts/run_runner_tests.py long-run", ran)
        self.assertIn("python3 scripts/run_runner_tests.py resume", ran)
        self.assertIn("RUNBOOK_DRIVER=pwsh python3 tests/test_runbook.py Runbook.test_review_repair_replay", ran)
        self.assertTrue(any(c.startswith("python3 scripts/secret_guard.py --range") for c in ran))

    def test_changed_workflow_command_is_found(self):
        changed = self.workflow.replace("run: bash tests/run.sh", "run: bash tests/run.sh --fast")
        self.assertNotEqual(changed, self.workflow)
        self.assertTrue(parity(self.data, changed))

    def test_new_workflow_command_is_found(self):
        changed = self.workflow.replace(
            "      - run: python3 scripts/secret_guard.py --tracked\n",
            "      - run: python3 scripts/secret_guard.py --tracked\n      - run: python3 scripts/extra.py\n")
        self.assertNotEqual(changed, self.workflow)
        errors = parity(self.data, changed)
        self.assertEqual(len(errors), 1)
        self.assertIn("extra.py", errors[0])

    def test_removed_workflow_command_is_found(self):
        changed = self.workflow.replace("      - run: python3 scripts/plan_preflight.py --all\n", "")
        changed = changed.replace("        run: python3 scripts/plan_preflight.py --all\n", "        run: echo skipped\n")
        self.assertNotEqual(changed, self.workflow)
        self.assertTrue(any("plan_preflight" in e for e in parity(self.data, changed)))

    def test_changed_declaration_is_found(self):
        for edit in ("add", "remove", "alter"):
            data = {**self.data, "levels": {**self.data["levels"], "full": dict(self.data["levels"]["full"])}}
            commands = list(data["levels"]["full"]["commands"])
            if edit == "add":
                commands.append("python3 scripts/extra.py")
            elif edit == "remove":
                commands.remove("bash tests/run.sh")
            else:
                commands[commands.index("bash tests/run.sh")] = "bash tests/run.sh --fast"
            data["levels"]["full"]["commands"] = commands
            with self.subTest(edit=edit):
                self.assertTrue(parity(data, self.workflow))

    def test_ci_only_entry_is_needed(self):
        data = {**self.data, "levels": {**self.data["levels"], "full": dict(self.data["levels"]["full"])}}
        data["levels"]["full"]["ci_only"] = []
        errors = parity(data, self.workflow)
        self.assertTrue(any("--range" in e for e in errors))

    def test_job_not_required_is_ignored(self):
        changed = self.workflow.replace("needs: [controls, check, runner-python, runner-mixed]",
                                        "needs: [controls, check, runner-python]")
        self.assertTrue(any("run-pwsh" in e for e in parity(self.data, changed)))


if __name__ == "__main__":
    unittest.main()

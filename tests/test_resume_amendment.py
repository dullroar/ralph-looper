#!/usr/bin/env python3
"""Run both drivers with a fake agent against retained step worktrees whose plan changed.

Run: python3 tests/test_resume_amendment.py
Uses scratch repositories. Costs no tokens. Needs git, bash, flock and python3. The PowerShell cases
are skipped if pwsh is not on PATH (the step gate requires pwsh separately).
"""
from __future__ import annotations

import fcntl
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent

# The agent logs its step. In mode `partial` it commits part of the work, so the gate fails.
AGENT = """#!/usr/bin/env bash
cat > /dev/null
echo "$RALPH_STEP" >> "$FAKE_LOG"
if [ "${FAKE_MODE:-ok}" = partial ]; then f="$RALPH_STEP.part"; else f="$RALPH_STEP.out"; fi
echo "work of $RALPH_STEP" > "$f"
git add -A && git commit -q -m "fake: $RALPH_STEP"
printf '{"result":"done","total_cost_usd":0.01}\\n'
"""


class BashDriver(unittest.TestCase):
    def command(self, jobs: int, iterations: int) -> list[str]:
        return [str(HERE / "ralph-looper"), "--repo", str(self.repo), "--plan", "p",
                "--jobs", str(jobs), "--max-iterations", str(iterations)]

    def reconcile_command(self, sid: str, head: str, reason: str, verify: bool) -> list[str]:
        return [str(HERE / "ralph-looper"), "--repo", str(self.repo), "--plan", "p", "--reconcile", sid,
                "--plan-head", head, "--reason", reason, *(["--verify-only"] if verify else [])]

    def status_command(self, sid: str) -> list[str]:
        return [str(HERE / "ralph-looper"), "--repo", str(self.repo), "--plan", "p", "--reconcile-status", sid]

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.repo = self.tmp / "demo"
        self.work = self.tmp / "work" / "demo" / "p"
        self.plan_wt = self.work / "worktrees" / "_plan"
        self.log = self.tmp / "calls"
        agent = self.tmp / "agent.sh"
        agent.write_text(AGENT, encoding="utf-8")
        # An inherited override wins over AGENT_CMD and starts a real agent.
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(("AGENT_CMD", "RALPH_")) and k != "LOCAL_AGENT_CMD"}
        self.env.update(RALPH_WORK=str(self.tmp / "work"), RALPH_AGENT="claude", AGENT_CMD=f"bash '{agent}'",
                        FAKE_LOG=str(self.log), SLEEP_SECS="0", MAX_ATTEMPTS="3",
                        GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
                        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")
        (self.repo / "plans/p/steps").mkdir(parents=True)
        self.git("init", "-q", "-b", "main")
        (self.repo / "plans/p/goal.md").write_text("# goal\n", encoding="utf-8")
        (self.repo / "plans/p/plan.md").write_text('---\ngist: "Read me when: test"\n---\n# plan\n', encoding="utf-8")
        (self.repo / "plans/p/loop.yaml").write_text("gate_shell: bash\nmax_attempts: 3\n", encoding="utf-8")

    # ---- helpers ----
    def git(self, *args: str, cwd: Path | None = None) -> str:
        run = subprocess.run(["git", "-C", str(cwd or self.repo), *args], env=self.env, capture_output=True,
                             text=True, check=True)
        return run.stdout.strip()

    def step(self, sid: str, root: Path | None = None, *, depends: str = "", extra: tuple[str, ...] = (),
             lane: str = "none", status: str = "pending", agent: str = "", gate: str = "",
             test_level: str = "") -> None:
        touches = "".join(f"  - {t}\n" for t in (f"{sid}.out", f"{sid}.part", *extra))
        path = (root or self.repo) / f"plans/p/steps/{sid}.md"
        path.write_text(f"---\nid: {sid}\nstatus: {status}\ndepends_on: [{depends}]\ntouches:\n{touches}"
                        f"lane: {lane}\ngate: {gate or f'test -f {sid}.out'}\n"
                        f"{f'agent: {agent}' + chr(10) if agent else ''}"
                        f"{f'test_level: {test_level}' + chr(10) if test_level else ''}---\n# {sid}\n", encoding="utf-8")

    def declare(self, command: str) -> Path:
        """Commit a test-levels.toml with one regression command and one full command. Return the marker file."""
        marker = self.tmp / "level-runs"
        (self.repo / "test-levels.toml").write_text(
            'schema_version = 1\n[levels.regression]\n'
            f'commands = ["echo regression >> {marker}; {command}"]\ntimeout_minutes = 1\n'
            f'[levels.full]\ncommands = ["echo full >> {marker}"]\ntimeout_minutes = 1\n', encoding="utf-8")
        return marker

    def start(self, *ids: str) -> None:
        for sid in ids:
            self.step(sid)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "init")

    def amend(self, message: str = "amend") -> None:
        self.git("add", "-A", cwd=self.plan_wt)
        self.git("commit", "-q", "-m", message, cwd=self.plan_wt)

    def run_loop(self, jobs: int = 1, iterations: int = 20, mode: str = "ok") -> tuple[int, str]:
        self.log.write_text("", encoding="utf-8")
        run = subprocess.run(self.command(jobs, iterations), env={**self.env, "FAKE_MODE": mode},
                             capture_output=True, text=True, timeout=300)
        return run.returncode, run.stdout + run.stderr

    def calls(self) -> list[str]:
        return sorted(self.log.read_text(encoding="utf-8").split())

    def retain(self) -> str:
        """Leave 01-a with committed partial work and a failed gate. Return the step head."""
        rc, out = self.run_loop(iterations=1, mode="partial")
        self.assertEqual((rc, self.calls()), (10, ["01-a"]), out)
        return self.git("rev-parse", "step/p/01-a")

    def status_of(self, sid: str) -> str:
        text = self.git("show", f"plan/p:plans/p/steps/{sid}.md")
        return next(line.split()[1] for line in text.splitlines() if line.startswith("status:"))

    def assert_kept(self, head: str) -> None:
        self.assertEqual(self.git("rev-parse", "step/p/01-a"), head)
        self.assertTrue((self.work / "worktrees/01-a/01-a.part").is_file())
        self.assertEqual((self.work / "attempts/01-a").read_text().strip(), "1")

    def assert_amended(self, out: str, key: str, base: str, head: str) -> None:
        plan_head_line = next((x for x in out.splitlines() if "AMENDED STEP 01-a:" in x), "")
        self.assertIn(f"the plan changed {key}", plan_head_line, out)
        self.assertIn(f"step base {base[:12]}, step head {head[:12]}, plan head ", plan_head_line)
        self.assertIn("Next: the orchestrator reconciles", plan_head_line)
        self.assertIn("WAITING FOR AMENDMENT RECONCILIATION: 01-a (not an operator gate)", out)
        self.assertNotIn("WAITING FOR OPERATOR", out)
        self.assertNotIn("stall breaker", out)

    def base_of(self, sid: str) -> str:
        return (self.work / "base" / sid).read_text().strip()

    # ---- cases ----
    def test_changed_scope_holds_the_step_and_runs_independent_work(self) -> None:
        self.start("01-a", "02-b")
        head = self.retain()
        base = self.base_of("01-a")
        self.step("01-a", self.plan_wt, extra=("shared.txt",))
        self.amend()
        plan_head = self.git("rev-parse", "plan/p")
        rc, out = self.run_loop()
        self.assertEqual((rc, self.calls()), (11, ["02-b"]), out)
        self.assert_amended(out, "touches", base, head)
        self.assertIn(f"plan head {plan_head[:12]}", out)
        self.assertEqual(self.status_of("02-b"), "done")
        self.assertEqual(self.git("show", "plan/p:02-b.out"), "work of 02-b")
        self.assert_kept(head)
        rc, out = self.run_loop()  # again: no spin, no launch, the same answer
        self.assertEqual((rc, self.calls()), (11, []), out)
        self.assert_amended(out, "touches", base, head)
        self.assertNotIn("batch 1:", out.split("start: repo=")[-1])
        self.assert_kept(head)

    def test_worktree_without_a_base_record(self) -> None:
        self.start("01-a")
        head = self.retain()
        base = self.base_of("01-a")
        (self.work / "base/01-a").unlink()
        self.step("01-a", self.plan_wt, gate="test -s 01-a.out")
        self.amend()
        rc, out = self.run_loop()
        self.assertEqual((rc, self.calls()), (11, []), out)
        self.assert_amended(out, "gate", base, head)
        self.assert_kept(head)

    def test_gate_mutation_with_base_record_blocks_then_clean_resumes(self) -> None:
        self.start("01-a")
        head = self.retain()
        base = self.base_of("01-a")
        self.step("01-a", self.plan_wt, gate="test -s 01-a.out")
        self.amend("change gate")
        rc, out = self.run_loop()
        self.assertEqual((rc, self.calls()), (11, []), out)
        self.assert_amended(out, "gate", base, head)
        self.assert_kept(head)

        self.step("01-a", self.plan_wt)
        self.amend("restore gate")
        rc, out = self.run_loop()
        self.assertEqual((rc, self.calls()), (0, ["01-a"]), out)
        self.assertIn("resuming step 01-a", out)
        self.assertNotIn("AMENDED STEP", out)
        self.assertEqual(self.status_of("01-a"), "done")

    def test_new_unsatisfied_dependency(self) -> None:
        self.start("01-a", "02-b")
        head = self.retain()
        base = self.base_of("01-a")
        self.step("03-d", self.plan_wt, status="blocked")
        self.step("01-a", self.plan_wt, depends="03-d")
        self.amend()
        rc, out = self.run_loop()
        self.assertEqual((rc, self.calls()), (11, ["02-b"]), out)
        self.assert_amended(out, "depends_on", base, head)
        self.assertIn("dependency not done: 03-d", out)
        self.assert_kept(head)

    def test_amendment_is_distinct_from_an_operator_gate(self) -> None:
        self.start("01-a")
        head = self.retain()
        self.step("03-op", self.plan_wt, agent="operator", gate=f"test -f '{self.tmp}/marker'")
        self.step("01-a", self.plan_wt, depends="03-op")
        self.amend()
        rc, out = self.run_loop()
        self.assertEqual((rc, self.calls()), (12, []), out)
        self.assertIn("WAITING FOR OPERATOR: 03-op", out)
        self.assertIn("WAITING FOR AMENDMENT RECONCILIATION: 01-a (not an operator gate)", out)
        self.assert_kept(head)

    def test_amended_lane_that_another_step_shares(self) -> None:
        self.start("01-a", "02-b")
        head = self.retain()
        base = self.base_of("01-a")
        self.step("01-a", self.plan_wt, lane="db")
        self.step("02-b", self.plan_wt, lane="db")
        self.amend()
        rc, out = self.run_loop(jobs=2)
        self.assertEqual((rc, self.calls()), (11, ["02-b"]), out)
        self.assert_amended(out, "lane", base, head)
        self.assertEqual(self.status_of("02-b"), "done")
        self.assert_kept(head)

    def test_retained_steps_in_one_lane_run_one_after_the_other(self) -> None:
        for sid in ("01-a", "02-b"):
            self.step(sid, lane="db")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "init")
        self.git("branch", "plan/p")
        (self.work / "base").mkdir(parents=True)
        for sid in ("01-a", "02-b"):
            self.git("worktree", "add", "-q", "-b", f"step/p/{sid}", str(self.work / "worktrees" / sid), "plan/p")
            (self.work / "base" / sid).write_text(self.git("rev-parse", "plan/p") + "\n")
        rc, out = self.run_loop(jobs=2)
        self.assertEqual((rc, self.calls()), (0, ["01-a", "02-b"]), out)
        self.assertIn("batch 1: 01-a\n", out)
        self.assertIn("batch 2: 02-b\n", out)

    def test_sibling_merge_with_an_unchanged_contract_resumes(self) -> None:
        self.start("01-a", "02-b")
        self.retain()
        (self.plan_wt / "02-b.out").write_text("sibling\n")
        self.step("02-b", self.plan_wt, status="done")
        path = self.plan_wt / "plans/p/steps/01-a.md"
        path.write_text(path.read_text() + "\nA note in the body is not part of the contract.\n")
        self.amend("sibling merge")
        rc, out = self.run_loop()
        self.assertEqual((rc, self.calls()), (0, ["01-a"]), out)
        self.assertIn("resuming step 01-a", out)
        self.assertNotIn("AMENDED STEP", out)
        self.assertEqual(self.status_of("01-a"), "done")

    def test_the_worker_copy_has_no_authority(self) -> None:
        self.start("01-a")
        self.retain()
        swt = self.work / "worktrees/01-a"
        self.step("01-a", self.plan_wt, extra=("shared.txt",))
        self.amend()
        self.step("01-a", swt, extra=("shared.txt",))
        self.git("add", "-A", cwd=swt)
        self.git("commit", "-q", "-m", "worker copies the amendment", cwd=swt)
        rc, out = self.run_loop()
        self.assertEqual((rc, self.calls()), (11, []), out)

    def test_reopened_dependency_holds_until_it_is_done(self) -> None:
        self.step("00b-first", status="done")
        self.step("01-a", depends="00b-first")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "init")
        head = self.retain()
        self.step("00b-first", self.plan_wt, status="blocked")
        self.amend("reopen")
        rc, out = self.run_loop()
        self.assertEqual((rc, self.calls()), (11, []), out)
        self.assertIn("HELD STEP 01-a: dependency not done: 00b-first.", out)
        self.assertNotIn("AMENDED STEP", out)
        self.assert_kept(head)
        self.step("00b-first", self.plan_wt, status="done")
        self.amend("done again")
        rc, out = self.run_loop()
        self.assertEqual((rc, self.calls()), (0, ["01-a"]), out)

    def test_removed_step_does_not_start(self) -> None:
        self.start("01-a", "02-b")
        head = self.retain()
        (self.plan_wt / "plans/p/steps/01-a.md").unlink()
        self.amend("remove")
        rc, out = self.run_loop()
        self.assertEqual((rc, self.calls()), (0, ["02-b"]), out)
        self.assertIn("AMENDED STEP 01-a: the plan no longer has this step.", out)
        self.assertEqual(self.git("rev-parse", "step/p/01-a"), head)

    # ---- reconcile ----
    def plan_head(self) -> str:
        return self.git("rev-parse", "plan/p")

    def reconcile(self, head: str = "", reason: str = "widen the scope", verify: bool = False) -> tuple[int, str]:
        self.log.write_text("", encoding="utf-8")
        run = subprocess.run(self.reconcile_command("01-a", head or self.plan_head(), reason, verify),
                             env=self.env, capture_output=True, text=True, timeout=300)
        self.assertEqual(self.calls(), [], "reconcile must start no worker")
        return run.returncode, run.stdout + run.stderr

    def amended_step(self, **change) -> str:
        """Retain 01-a, then commit an amendment of its contract. Return the old step head."""
        self.start("01-a")
        head = self.retain()
        self.step("01-a", self.plan_wt, **(change or {"extra": ("shared.txt",)}))
        self.amend()
        return head

    def assert_refused(self, result: tuple[int, str], text: str, head: str) -> None:
        rc, out = result
        self.assertEqual(rc, 11, out)
        self.assertIn("REFUSED", out)
        self.assertIn(text, out)
        self.assertEqual(self.git("rev-parse", "step/p/01-a"), head)
        self.assertEqual((self.work / "attempts/01-a").read_text().strip(), "1")
        self.assertFalse((self.work / "reconcile/01-a.json").exists())

    def records(self) -> list[dict]:
        return json.loads((self.work / "reconcile/01-a.json").read_text(encoding="utf-8"))

    def ledger(self) -> str:
        return (self.work / "ledger.jsonl").read_text(encoding="utf-8")

    def commit_in_step(self, message: str = "worker") -> str:
        swt = self.work / "worktrees/01-a"
        self.git("add", "-A", cwd=swt)
        self.git("commit", "-q", "-m", message, cwd=swt)
        return self.git("rev-parse", "step/p/01-a")

    def test_reconcile_then_resume_keeps_work_and_history(self) -> None:
        head = self.amended_step()
        old_base, new_base, ledger = self.base_of("01-a"), self.plan_head(), self.ledger()
        rc, out = self.reconcile()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.base_of("01-a"), new_base)
        step_head = self.git("rev-parse", "step/p/01-a")
        self.git("merge-base", "--is-ancestor", head, step_head)
        self.git("merge-base", "--is-ancestor", new_base, step_head)
        self.assertEqual(self.git("rev-parse", f"refs/ralph/reconcile/p/01-a/{head[:12]}"), head)
        entry = self.records()[0]
        self.assertEqual([entry[k] for k in ("state", "step", "reason", "old_base", "new_base", "old_head",
                                             "previous_attempts")],
                         ["done", "01-a", "widen the scope", old_base, new_base, head, 1])
        self.assertEqual((self.work / "attempts/01-a").read_text().strip(), "1")
        self.assertEqual(self.ledger(), ledger)
        rc, out = self.reconcile(head=new_base)  # repeated: no change
        self.assertEqual(rc, 0, out)
        self.assertIn("already reconciled", out)
        self.assertEqual((self.git("rev-parse", "step/p/01-a"), len(self.records())), (step_head, 1))
        rc, out = self.run_loop()
        self.assertEqual((rc, self.calls()), (0, ["01-a"]), out)
        self.assertEqual(self.git("show", "plan/p:01-a.part"), "work of 01-a")
        self.assertTrue(self.ledger().startswith(ledger))

    def test_verify_only_merges_without_a_worker(self) -> None:
        self.amended_step(gate="test -f 01-a.part")
        new_base = self.plan_head()
        rc, out = self.reconcile(verify=True)
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.status_of("01-a"), "done")
        self.assertEqual(self.git("show", "plan/p:01-a.part"), "work of 01-a")
        self.assertFalse((self.work / "worktrees/01-a").exists())
        rc, out = self.reconcile(head=new_base, verify=True)
        self.assertEqual(rc, 0, out)
        self.assertIn("merged before", out)

    def test_verify_only_failed_gate_stays_open(self) -> None:
        self.amended_step()
        rc, out = self.reconcile(verify=True)
        self.assertEqual(rc, 11, out)
        self.assertIn("gate FAILED", out)
        self.assertEqual(self.status_of("01-a"), "pending")
        self.assertEqual((self.work / "attempts/01-a").read_text().strip(), "1")
        self.assertTrue((self.work / "worktrees/01-a/01-a.part").is_file())

    def test_amended_test_level_needs_reconciliation(self) -> None:
        self.start("01-a")
        head = self.retain()
        base = self.base_of("01-a")
        self.step("01-a", self.plan_wt, test_level="regression")
        self.amend()
        rc, out = self.run_loop()
        self.assertEqual((rc, self.calls()), (11, []), out)
        self.assert_amended(out, "test_level", base, head)
        self.assert_kept(head)

    def test_verify_only_runs_the_owed_level(self) -> None:
        marker = self.declare("exit 1")
        self.amended_step(gate="test -f 01-a.part", test_level="regression")
        rc, out = self.reconcile(verify=True)
        self.assertEqual(rc, 11, out)
        self.assertIn("escalation check FAILED (regression level, rule test_level", out)
        self.assertEqual(marker.read_text().split(), ["regression"])
        self.assertEqual(self.status_of("01-a"), "pending")
        self.assertEqual((self.work / "attempts/01-a").read_text().strip(), "1")
        self.assertTrue((self.work / "worktrees/01-a/01-a.part").is_file())

    def test_verify_only_merges_after_the_owed_level_passes(self) -> None:
        marker = self.declare("true")
        self.amended_step(gate="test -f 01-a.part", test_level="regression")
        rc, out = self.reconcile(verify=True)
        self.assertEqual(rc, 0, out)
        self.assertEqual(marker.read_text().split(), ["regression"])
        self.assertEqual(self.status_of("01-a"), "done")

    def test_verify_only_applies_the_amended_scope(self) -> None:
        self.start("01-a")
        self.retain()
        self.step("01-a", self.plan_wt, gate="test -f 01-a.part")
        path = self.plan_wt / "plans/p/steps/01-a.md"
        path.write_text(path.read_text().replace("  - 01-a.part\n", ""))
        self.amend("narrow")
        rc, out = self.reconcile(verify=True)
        self.assertEqual(rc, 11, out)
        self.assertIn("outside touches: 01-a.part", out)
        self.assertEqual(self.status_of("01-a"), "pending")

    def test_reconcile_refusals_change_nothing(self) -> None:
        head = self.amended_step()
        self.assert_refused(self.reconcile(reason="  "), "--reason", head)
        self.assert_refused(self.reconcile(head=self.base_of("01-a")), "the plan head is", head)
        swt = self.work / "worktrees/01-a"
        (swt / "dirty.txt").write_text("x\n")
        self.assert_refused(self.reconcile(), "uncommitted changes", head)
        self.assertTrue((swt / "dirty.txt").is_file())
        (swt / "dirty.txt").unlink()
        self.git("switch", "-q", "-c", "other", cwd=swt)
        self.assert_refused(self.reconcile(), "not on refs/heads/step/p/01-a", head)
        self.git("switch", "-q", "step/p/01-a", cwd=swt)
        self.step("01-a", self.plan_wt, depends="09-none")
        self.amend("unknown dependency")
        self.assert_refused(self.reconcile(), "invalid graph", head)
        self.step("03-d", self.plan_wt, status="blocked")
        self.step("01-a", self.plan_wt, depends="03-d")
        self.amend("unmet")
        self.assert_refused(self.reconcile(), "dependency not done: 03-d", head)

    def test_reconcile_needs_an_amendment(self) -> None:
        self.start("01-a")
        head = self.retain()
        self.assert_refused(self.reconcile(), "no amendment", head)

    def test_live_run_blocks_reconcile(self) -> None:
        head = self.amended_step()
        with open(self.work / ".lock", "a", encoding="utf-8") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            rc, out = self.reconcile()
        self.assertEqual(rc, 3, out)
        self.assertEqual(self.git("rev-parse", "step/p/01-a"), head)

    def test_overlap_with_active_work(self) -> None:
        self.start("01-a", "02-b")
        rc, out = self.run_loop(jobs=2, iterations=1, mode="partial")
        self.assertEqual(rc, 10, out)
        head = self.git("rev-parse", "step/p/01-a")
        self.step("01-a", self.plan_wt, extra=("02-b.out",))
        self.amend()
        self.assert_refused(self.reconcile(), "overlaps the active step 02-b", head)

    def test_sibling_merge_and_old_format_worktree(self) -> None:
        self.start("01-a", "02-b")
        self.retain()
        (self.work / "base/01-a").unlink()
        (self.plan_wt / "02-b.out").write_text("sibling\n")
        self.step("02-b", self.plan_wt, status="done")
        self.step("01-a", self.plan_wt, depends="02-b", gate="test -f 01-a.part && test -f 02-b.out")
        self.amend("sibling and amendment")
        rc, out = self.reconcile(verify=True)
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.git("show", "plan/p:01-a.part"), "work of 01-a")
        self.assertEqual(self.git("show", "plan/p:02-b.out"), "sibling")

    def test_conflict_is_recoverable_by_hand(self) -> None:
        self.start("01-a")
        self.retain()
        swt = self.work / "worktrees/01-a"
        (swt / "01-a.part").write_text("worker\n")
        head = self.commit_in_step()
        (self.plan_wt / "01-a.part").write_text("plan\n")
        self.step("01-a", self.plan_wt, extra=("shared.txt",))
        self.amend("conflict")
        self.assert_refused(self.reconcile(), "merge conflict", head)
        self.assertEqual(self.git("status", "--porcelain", cwd=swt), "")
        run = subprocess.run(self.status_command("01-a"), env=self.env, capture_output=True, text=True, timeout=300)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn("verdict: amended", run.stdout)
        self.assertIn(f"step head: {head}", run.stdout)
        self.git("merge", "-q", "-X", "ours", "-m", "by hand", "plan/p", cwd=swt)
        rc, out = self.reconcile()
        self.assertEqual(rc, 0, out)
        self.assertEqual((swt / "01-a.part").read_text(), "worker\n")

    def test_worker_contract_edit_is_not_reconciled(self) -> None:
        self.start("01-a")
        self.retain()
        self.step("01-a", self.work / "worktrees/01-a", gate="true")
        head = self.commit_in_step("worker edits the gate")
        self.step("01-a", self.plan_wt, extra=("shared.txt",))
        self.amend()
        rc, out = self.reconcile()
        self.assertEqual(rc, 11, out)
        self.assertEqual(self.git("rev-parse", "step/p/01-a"), head)

    def test_interrupted_reconcile_completes_on_the_next_run(self) -> None:
        self.amended_step()
        old_base, new_base = self.base_of("01-a"), self.plan_head()
        rc, out = self.reconcile()
        self.assertEqual(rc, 0, out)
        step_head = self.git("rev-parse", "step/p/01-a")
        # The state of a stop after the Git update and before the runtime updates.
        records = self.records()
        records[0]["state"] = "started"
        (self.work / "reconcile/01-a.json").write_text(json.dumps(records), encoding="utf-8")
        (self.work / "base/01-a").write_text(old_base + "\n")
        rc, out = self.run_loop()
        self.assertEqual((rc, self.calls()), (11, []), out)
        rc, out = self.reconcile(head=new_base)
        self.assertEqual(rc, 0, out)
        self.assertEqual((self.base_of("01-a"), self.records()[0]["state"], len(self.records())),
                         (new_base, "done", 1))
        self.assertEqual(self.git("rev-parse", "step/p/01-a"), step_head)

    def test_fanout_child_needs_the_recorded_amendment(self) -> None:
        head = self.amended_step()
        commit = self.plan_head()
        record = self.tmp / "work/fanout/parent/wave/targets/demo.json"
        record.parent.mkdir(parents=True)
        record.write_text(json.dumps({"child_plan": "p"}), encoding="utf-8")
        self.assert_refused(self.reconcile(), "fanout.py amend", head)
        record.write_text(json.dumps({"child_plan": "p", "amendments": [{"commit": commit}]}), encoding="utf-8")
        rc, out = self.reconcile()
        self.assertEqual(rc, 0, out)


@unittest.skipUnless(shutil.which("pwsh"), "pwsh is not installed")
class PowerShellDriver(BashDriver):
    def command(self, jobs: int, iterations: int) -> list[str]:
        return ["pwsh", "-NoProfile", "-File", str(HERE / "ralph-looper.ps1"), "-Repo", str(self.repo),
                "-Plan", "p", "-Jobs", str(jobs), "-MaxIterations", str(iterations)]

    def reconcile_command(self, sid: str, head: str, reason: str, verify: bool) -> list[str]:
        return ["pwsh", "-NoProfile", "-File", str(HERE / "ralph-looper.ps1"), "-Repo", str(self.repo),
                "-Plan", "p", "-Reconcile", sid, "-PlanHead", head, "-Reason", reason,
                *(["-VerifyOnly"] if verify else [])]

    def status_command(self, sid: str) -> list[str]:
        return ["pwsh", "-NoProfile", "-File", str(HERE / "ralph-looper.ps1"), "-Repo", str(self.repo),
                "-Plan", "p", "-ReconcileStatus", sid]


if __name__ == "__main__":
    unittest.main()

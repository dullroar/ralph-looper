#!/usr/bin/env python3
"""Run both drivers with a fake agent against targets with and without a plan checker.

Run: python3 tests/test_target_preflight.py
Uses scratch repositories. Costs no tokens. Needs git, bash, flock and python3. The PowerShell cases
are skipped if pwsh is not on PATH (the step gate requires pwsh separately).
The checker here is a small stand-in with the exit codes of the template checker. The real rules stay
in the target repository.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent

# Exit 0 = pass (with notes), 1 = conflict, 2 = malformed input. Each run adds one line to CHECK_LOG.
CHECKER = r'''import os, re, sys
from pathlib import Path

plan = Path(sys.argv[1])
with open(os.environ["CHECK_LOG"], "a") as log:
    log.write(f"{sys.argv[1]} token={os.environ.get('GH_TOKEN', 'none')} root={Path('scripts').is_dir()}\n")
steps = {}
for file in sorted((plan / "steps").glob("*.md")):
    text = file.read_text()
    found = {k: re.search(rf"^{k}: *(.*)$", text, re.M) for k in ("status", "depends_on", "lane")}
    if not all(found.values()):
        print(f"plan_preflight: {plan}: steps/{file.name}: missing step front matter", file=sys.stderr)
        sys.exit(2)
    meta = {k: m[1].strip() for k, m in found.items()}
    meta["touches"] = set(re.findall(r"^  - (.*)$", text, re.M))
    steps[file.stem] = meta
live = [s for s in steps if steps[s]["status"] != "done"]
result = 0
for i, a in enumerate(live):
    for b in live[i + 1:]:
        x, y = steps[a], steps[b]
        if a in y["depends_on"] or b in x["depends_on"]:
            continue
        shared = x["touches"] & y["touches"]
        lane = x["lane"] != "none" and x["lane"] == y["lane"]
        if shared or lane:
            kind = "note" if all(p.endswith(".note") for p in shared) and not lane else "error"
            print(f"{plan}: {kind}: {a} and {b} can be ready together; {sorted(shared) or x['lane']}")
            result = result or (1 if kind == "error" else 0)
sys.exit(result)
'''

# The agent logs its step. FAKE_ACT is a shell script that it runs first in the step worktree.
AGENT = """#!/usr/bin/env bash
cat > /dev/null
echo "$RALPH_STEP" >> "$FAKE_LOG"
if [ -n "${FAKE_ACT:-}" ]; then . "$FAKE_ACT"; fi
echo "work of $RALPH_STEP" > "$RALPH_STEP.out"
git add -A && git commit -q -m "fake: $RALPH_STEP"
printf '{"result":"done","total_cost_usd":0.01}\\n'
"""


class BashDriver(unittest.TestCase):
    def command(self, iterations: int) -> list[str]:
        return [str(HERE / "ralph-looper"), "--repo", str(self.repo), "--plan", "p",
                "--max-iterations", str(iterations)]

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.repo = self.tmp / "demo"
        self.work = self.tmp / "work" / "demo" / "p"
        self.plan_wt = self.work / "worktrees" / "_plan"
        self.log = self.tmp / "calls"
        self.check_log = self.tmp / "checks"
        agent = self.tmp / "agent.sh"
        agent.write_text(AGENT, encoding="utf-8")
        # An inherited override wins over AGENT_CMD and starts a real agent.
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(("AGENT_CMD", "RALPH_")) and k != "LOCAL_AGENT_CMD"}
        self.env.update(RALPH_WORK=str(self.tmp / "work"), RALPH_AGENT="claude", AGENT_CMD=f"bash '{agent}'",
                        FAKE_LOG=str(self.log), CHECK_LOG=str(self.check_log), GH_TOKEN="placeholder",
                        SLEEP_SECS="0", MAX_ATTEMPTS="3",
                        GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
                        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")
        (self.repo / "plans/p/steps").mkdir(parents=True)
        (self.repo / "scripts").mkdir()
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
             lane: str = "none", gate: str = "") -> None:
        touches = "".join(f"  - {t}\n" for t in (f"{sid}.out", *extra))
        path = (root or self.repo) / f"plans/p/steps/{sid}.md"
        path.write_text(f"---\nid: {sid}\nstatus: pending\ndepends_on: [{depends}]\ntouches:\n{touches}"
                        f"lane: {lane}\ngate: {gate or f'test -f {sid}.out'}\n---\n# {sid}\n", encoding="utf-8")

    def commit(self, checker: str | None = CHECKER) -> None:
        if checker is not None:
            (self.repo / "scripts/plan_preflight.py").write_text(checker, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "init")

    def amend(self) -> None:
        self.git("add", "-A", cwd=self.plan_wt)
        self.git("commit", "-q", "-m", "amend", cwd=self.plan_wt)

    def run_loop(self, iterations: int = 20, act: str = "") -> tuple[int, str]:
        """Return the exit code and the output. Clears the launch and check counters."""
        self.log.write_text("", encoding="utf-8")
        self.check_log.write_text("", encoding="utf-8")
        env = dict(self.env)
        if act:
            (self.tmp / "act.sh").write_text(act, encoding="utf-8")
            env["FAKE_ACT"] = str(self.tmp / "act.sh")
        run = subprocess.run(self.command(iterations), env=env, capture_output=True, text=True, timeout=300)
        return run.returncode, run.stdout + run.stderr

    def calls(self) -> list[str]:
        return self.log.read_text(encoding="utf-8").split()

    def checks(self) -> list[str]:
        return self.check_log.read_text(encoding="utf-8").splitlines()

    def assert_refused(self, result: tuple[int, str], *texts: str) -> None:
        rc, out = result
        self.assertEqual((rc, self.calls()), (11, []), out)
        for text in ("PREFLIGHT FAILED: no worker started", *texts):
            self.assertIn(text, out)
        self.assertEqual(list((self.work / "attempts").iterdir()), [])
        self.assertFalse((self.work / "ledger.jsonl").exists())

    def latent(self, **second) -> None:
        """01-a is ready alone. 02-b and 03-c become ready together after it."""
        self.step("01-a")
        self.step("02-b", depends="01-a", **second)
        self.step("03-c", depends="01-a", **second)

    # ---- cases ----
    def test_clean_plan_runs_with_the_committed_checker(self) -> None:
        self.step("01-a")
        self.step("02-b", depends="01-a")
        self.commit()
        rc, out = self.run_loop()
        self.assertEqual((rc, self.calls()), (0, ["01-a", "02-b"]), out)
        self.assertIn("preflight: passed at plan commit", out)
        self.assertEqual(set(self.checks()), {"plans/p token=none root=True"})

    def test_latent_path_overlap_stops_the_first_worker_until_corrected(self) -> None:
        self.latent(extra=("shared.txt",))
        self.commit()
        self.assert_refused(self.run_loop(), "error: 02-b and 03-c can be ready together", "exit 1")
        self.assert_refused(self.run_loop(), "02-b and 03-c")  # a restart checks again
        self.assertEqual(len(self.checks()), 1)
        self.step("03-c", self.plan_wt, depends="02-b", extra=("shared.txt",))
        self.amend()
        rc, out = self.run_loop(iterations=1)
        self.assertEqual((rc, self.calls()), (10, ["01-a"]), out)

    def test_shared_lane_stops_dispatch(self) -> None:
        self.latent(lane="db")
        self.commit()
        self.assert_refused(self.run_loop(), "02-b and 03-c", "db")

    def test_a_note_permits_dispatch(self) -> None:
        self.latent(extra=("shared.note",))
        self.commit()
        rc, out = self.run_loop()
        self.assertEqual((rc, self.calls()), (0, ["01-a", "02-b", "03-c"]), out)
        self.assertIn("note: 02-b and 03-c", out)

    def test_malformed_step_is_a_checker_error(self) -> None:
        self.step("01-a")
        (self.repo / "plans/p/steps/02-bad.md").write_text("# no front matter\n", encoding="utf-8")
        self.commit()
        self.assert_refused(self.run_loop(), "steps/02-bad.md: missing step front matter", "exit 2")

    def test_broken_checker_fails(self) -> None:
        self.step("01-a")
        self.commit("def broken(:\n")
        self.assert_refused(self.run_loop(), "SyntaxError")

    def test_checker_that_is_not_a_file_fails(self) -> None:
        self.step("01-a")
        (self.repo / "scripts/plan_preflight.py").mkdir()
        (self.repo / "scripts/plan_preflight.py/x").write_text("x\n", encoding="utf-8")
        self.commit(None)
        self.assert_refused(self.run_loop(), "is not a regular file")

    def test_absent_checker_gives_a_notice_and_runs(self) -> None:
        self.step("01-a")
        self.step("02-b", depends="01-a")
        self.commit(None)
        rc, out = self.run_loop()
        self.assertEqual((rc, self.calls()), (0, ["01-a", "02-b"]), out)
        self.assertIn("has no scripts/plan_preflight.py. The plan is NOT CHECKED", out)
        self.assertNotIn("preflight: passed", out)

    def test_worker_and_uncommitted_copies_are_not_used(self) -> None:
        self.step("01-a", gate="false")
        self.step("02-b", extra=())
        self.commit()
        # The worker replaces the checker in its worktree. The retained worktree keeps that copy.
        rc, out = self.run_loop(iterations=1, act='echo "raise SystemExit(0)" > scripts/plan_preflight.py\n')
        self.assertEqual((rc, self.calls()), (10, ["01-a"]), out)
        self.step("01-a", self.plan_wt, gate="false", lane="db")
        self.step("02-b", self.plan_wt, lane="db")
        self.amend()
        # An uncommitted edit of the plan worktree cannot hide the conflict.
        (self.plan_wt / "scripts/plan_preflight.py").write_text("raise SystemExit(0)\n", encoding="utf-8")
        rc, out = self.run_loop()
        self.assertEqual((rc, self.calls()), (11, []), out)
        self.assertIn("01-a and 02-b", out)

    def test_a_passing_result_is_used_again_for_equal_inputs(self) -> None:
        self.step("01-a", gate="false")
        self.commit()
        rc, out = self.run_loop(iterations=2)
        self.assertEqual((rc, self.calls(), len(self.checks())), (10, ["01-a", "01-a"], 1), out)
        rc, out = self.run_loop(iterations=1)  # a new process checks again
        # Stop rule of step 03b: two launches with no change block the step.
        # The second run finds the step blocked and exits 11 without a launch.
        self.assertEqual((rc, len(self.checks())), (11, 1), out)

    def test_steps_added_by_an_audit_are_checked_before_the_next_batch(self) -> None:
        self.step("01-audit", extra=("plans/p/steps/*.md",))
        self.commit()
        added = ""
        for sid in ("02-b", "03-c"):
            added += (f"printf -- '---\\nid: {sid}\\nstatus: pending\\ndepends_on: [01-audit]\\ntouches:\\n"
                      f"  - {sid}.out\\n  - shared.txt\\nlane: none\\ngate: test -f {sid}.out\\n---\\n' "
                      f"> plans/p/steps/{sid}.md\n")
        rc, out = self.run_loop(act=added)
        self.assertEqual((rc, self.calls()), (11, ["01-audit"]), out)
        self.assertIn("02-b and 03-c", out)
        self.step("03-c", self.plan_wt, depends="02-b", extra=("shared.txt",))
        self.amend()
        rc, out = self.run_loop()
        self.assertEqual((rc, self.calls()), (0, ["02-b", "03-c"]), out)

    def test_a_checker_changed_between_batches_is_used(self) -> None:
        self.step("01-a")
        self.step("02-b", depends="01-a")
        self.commit()
        act = ('P="$RALPH_WORK/demo/p/worktrees/_plan"\n'
               'echo "raise SystemExit(\'new rule\')" > "$P/scripts/plan_preflight.py"\n'
               'git -C "$P" commit -q -am "new checker"\n')
        rc, out = self.run_loop(act=act)
        self.assertEqual((rc, self.calls()), (11, ["01-a"]), out)
        self.assertIn("new rule", out)


@unittest.skipUnless(shutil.which("pwsh"), "pwsh not installed")
class PowerShellDriver(BashDriver):
    def command(self, iterations: int) -> list[str]:
        return ["pwsh", "-NoProfile", "-File", str(HERE / "ralph-looper.ps1"), "-Repo", str(self.repo),
                "-Plan", "p", "-MaxIterations", str(iterations)]


if __name__ == "__main__":
    unittest.main()

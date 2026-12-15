#!/usr/bin/env python3
"""Run me when: I changed the test schedule (levels, escalation, checkpoints, acceptance, evidence or the retry stop
rules) and I need the numbers of the plan test-scheduling, criteria 1 to 6 and 10.

Replays one plan on the old runner (the commit that added the plan test-scheduling) and on the new runner (this working
tree). Scratch repositories, a fake agent, script steps and fixed inputs. No model, no network.

The target has a small real unittest suite. `suite.sh LABEL` runs the suite and appends `LABEL WHO` to a counter file.
WHO is `worker` when the fake agent runs the gate of its step, and `driver` when the driver runs a command. The target
has 8 steps, `regression_every: 4` and one step (05-e) that changes a shared fixture.

  1  runs of the full command: old runner with the full command in each gate, new runner with focused gates
  2  test IDs of the acceptance run against a full run on the same tree, and on the tree of the old runner
  3  freshness verdict after each change of the evidence (nine changes, one clean control)
  4  a step that breaks the shared fixture does not merge. A step that breaks a test of an earlier step is found at
     the next regression checkpoint and its merge is named
  5  the existing suites through their normal commands (only with REPLAY_SUITES=1: they take minutes)
  6  a plan without a declaration on both runners: equal lines, plus one notice. lib/report.py reads both ledgers
  10 worker launches in the nine cases of step 03b on both runners, and tools/retry_stats.py on a synthetic ledger

Usage: test_schedule_replay.py              (the shell of RUNBOOK_DRIVER: bash by default, or pwsh)
Environment: RUNBOOK_DRIVER=bash|pwsh   the driver shell, as in tests/test_runbook.py
             REPLAY_SUITES=1            also run criterion 5
             REPLAY_OUT=FILE            write the measured values as JSON to FILE (outside the repository)
Needs git, bash, flock, python3 and, for pwsh, PowerShell 7."""
from __future__ import annotations

import collections
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "lib"))
sys.path.insert(0, str(HERE / "tests"))
import evidence  # noqa: E402
import test_retry_policy as retry_cases  # noqa: E402

# The scratch repositories commit with this identity; a CI runner has no global git identity.
for _k, _v in (("GIT_AUTHOR_NAME", "t"), ("GIT_AUTHOR_EMAIL", "t@example.com"),
               ("GIT_COMMITTER_NAME", "t"), ("GIT_COMMITTER_EMAIL", "t@example.com")):
    os.environ.setdefault(_k, _v)

DRIVER = os.environ.get("RUNBOOK_DRIVER", "bash")
PLAN = "replay"
STEPS = ["01-a", "02-b", "03-c", "04-d", "05-e", "06-f", "07-g", "08-h"]
FIXTURE_STEP = "05-e"
IDENT = dict(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t",
             GIT_COMMITTER_EMAIL="t@example.com")
MEASURED: dict = {"driver": DRIVER}

SUITE = """#!/usr/bin/env bash
echo "$1 ${REPLAY_WHO:-driver}" >> "$REPLAY_COUNT"
export PYTHONDONTWRITEBYTECODE=1
exec python3 -m unittest discover -s tests -v 2>&1
"""
FOCUSED = """#!/usr/bin/env bash
echo "focused ${REPLAY_WHO:-driver}" >> "$REPLAY_COUNT"
export PYTHONDONTWRITEBYTECODE=1
exec python3 -m unittest discover -s tests -p "test_step$1.py" 2>&1
"""
TEST_FIXTURE = """import json
import unittest
from pathlib import Path


class Fixture(unittest.TestCase):
    def test_shared_fixture(self):
        data = json.loads((Path(__file__).resolve().parent / "fixtures" / "shared.json").read_text())
        self.assertGreaterEqual(len(data["items"]), 3)
"""
AGENT = r"""#!/usr/bin/env bash
cat > /dev/null
echo "$RALPH_STEP" >> "$REPLAY_CASE/launches"
n="${RALPH_STEP%%-*}"
echo "done by fake agent" > "$RALPH_STEP.out"
check="self.assertTrue(core.VALUE >= 0)"
[ "$n" = "01" ] && check="self.assertEqual(core.VALUE, 1)"
printf 'import sys\nimport unittest\nfrom pathlib import Path\nsys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))\nimport core\n\n\nclass Step%s(unittest.TestCase):\n    def test_value(self):\n        %s\n' "$n" "$check" > "tests/test_step$n.py"
if [ "$RALPH_STEP" = "${REPLAY_FIXTURE_STEP:-}" ]; then
  if [ -n "${REPLAY_FIXTURE_BREAK:-}" ]; then echo "not json" > tests/fixtures/shared.json
  else echo '{"items": [1, 2, 3, 4]}' > tests/fixtures/shared.json; fi
fi
if [ "$RALPH_STEP" = "${REPLAY_BREAK_STEP:-}" ]; then echo "VALUE = 2" > src/core.py; fi
gate=$(sed -n 's/^gate: //p' "plans/${RALPH_PLAN}/steps/${RALPH_STEP}.md")
REPLAY_WHO=worker bash -c "$gate" > /dev/null 2>&1 || true
git add -A && git commit -q -m "fake: ${RALPH_STEP}"
printf '{"result":"STEP-RESULT: %s done","total_cost_usd":0.01,"num_turns":1,"usage":{"input_tokens":1,"output_tokens":1}}\n' "$RALPH_STEP"
"""
DECLARATION = """schema_version = 1

[levels.regression]
commands = ["bash suite.sh regression"]
timeout_minutes = 5

[levels.full]
commands = ["bash suite.sh full"]
timeout_minutes = 5
ids = "unittest-verbose"

[[escalate]]
reason = "the shared fixture serves many tests"
paths = ["tests/fixtures/**"]
level = "full"
compare_ids = true
"""


def git(cwd, *args, check=True) -> str:
    run = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=dict(os.environ, **IDENT))
    if check and run.returncode != 0:
        raise AssertionError(f"git {' '.join(args)}: {run.stderr}")
    return run.stdout.strip()


def driver_command(root: Path, repo: Path, plan: str) -> list[str]:
    if DRIVER == "bash":
        return [str(root / "ralph-looper"), "--repo", str(repo), "--plan", plan]
    return ["pwsh", "-NoProfile", "-File", str(root / "ralph-looper.ps1"), "-Repo", str(repo), "-Plan", plan]


class Target:
    """A scratch repository with the small suite and one plan. `new` means focused gates and a declaration."""

    def __init__(self, base: Path, name: str, root: Path, new: bool, declared: bool = True, steps=STEPS,
                 every: int = 4, plan: str = PLAN):
        self.root, self.new, self.plan, self.steps = root, new, plan, list(steps)
        self.base = base / name
        self.repo, self.work, self.case = self.base / "demo", self.base / "work", self.base / "case"
        for folder in (self.repo, self.case):
            folder.mkdir(parents=True)
        self.count = self.case / "counter"
        git(self.repo, "init", "-q", "-b", "main")
        write = lambda rel, text: ((self.repo / rel).parent.mkdir(parents=True, exist_ok=True),  # noqa: E731
                                   (self.repo / rel).write_text(text))
        write("suite.sh", SUITE)
        write("focused.sh", FOCUSED)
        write(".gitignore", "__pycache__/\n")
        write("src/core.py", "VALUE = 1\n")
        write("tests/fixtures/shared.json", '{"items": [1, 2, 3]}\n')
        write("tests/test_fixture.py", TEST_FIXTURE)
        if new and declared:
            write("test-levels.toml", DECLARATION)
        agent = self.base / "agent.sh"
        agent.write_text(AGENT)
        self.agent = agent
        folder = self.repo / "plans" / plan
        (folder / "steps").mkdir(parents=True)
        (folder / "goal.md").write_text("# goal\n")
        (folder / "plan.md").write_text('---\ngist: "Read me when: replay"\n---\n# plan\n')
        loop = "max_attempts: 1\ngate_shell: bash\n" + (f"regression_every: {every}\n" if new else "")
        (folder / "loop.yaml").write_text(loop)
        previous = ""
        for sid in self.steps:
            n = sid.split("-")[0]
            gate = f"bash focused.sh {n}" if new else "bash suite.sh full"
            touches = "".join(f"  - {t}\n" for t in (f"{sid}.out", f"tests/test_step{n}.py",
                                                    "tests/fixtures/shared.json", "src/core.py"))
            (folder / "steps" / f"{sid}.md").write_text(
                f"---\nid: {sid}\nstatus: pending\ndepends_on: [{previous}]\ntouches:\n{touches}lane: none\n"
                f"gate: {gate} && test -f {sid}.out\n---\n# {sid}\n")
            previous = sid
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "target")

    def run(self, **extra) -> tuple[subprocess.CompletedProcess, float]:
        env = {k: v for k, v in os.environ.items() if not k.startswith("AGENT_CMD") and k != "LOCAL_AGENT_CMD"
               and not k.startswith("REPLAY_") and not k.startswith("FAKE_")}
        env.update(IDENT, RALPH_WORK=str(self.work), AGENT_CMD=f"bash {self.agent}", RALPH_AGENT="claude",
                   SLEEP_SECS="0", REPLAY_COUNT=str(self.count), REPLAY_CASE=str(self.case))
        env.update(extra)
        start = time.monotonic()
        run = subprocess.run(driver_command(self.root, self.repo, self.plan), capture_output=True, text=True, env=env,
                             timeout=900)
        return run, time.monotonic() - start

    def counts(self) -> collections.Counter:
        lines = self.count.read_text().splitlines() if self.count.exists() else []
        return collections.Counter(tuple(line.split()) for line in lines)

    def runs(self, label: str) -> int:
        return sum(n for (name, _), n in self.counts().items() if name == label)

    def launches(self) -> int:
        f = self.case / "launches"
        return len(f.read_text().split()) if f.exists() else 0

    def plan_work(self) -> Path:
        return self.work / "demo" / self.plan

    def records(self, kind=None) -> list[dict]:
        f = self.plan_work() / "evidence.jsonl"
        rows = [json.loads(x) for x in f.read_text().splitlines() if x.strip()] if f.exists() else []
        return [r for r in rows if kind is None or r.get("kind") == kind]

    def status(self, sid: str) -> str:
        text = git(self.repo, "show", f"plan/{self.plan}:plans/{self.plan}/steps/{sid}.md")
        return re.search(r"^status: (\w+)$", text, re.M)[1]

    def head(self) -> str:
        return git(self.repo, "rev-parse", f"plan/{self.plan}")


def export(commit_repo: Path, commit: str, dest: Path) -> Path:
    dest.mkdir(parents=True)
    tar = subprocess.run(["git", "-C", str(commit_repo), "archive", commit], capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", str(dest)], input=tar, check=True)
    return dest


def collect_ids(tree: Path, out: Path) -> str:
    """Run the full suite on a tree with the old gate command and write its test IDs to OUT."""
    env = dict(os.environ, REPLAY_COUNT=str(out.with_suffix(".count")), PYTHONDONTWRITEBYTECODE="1")
    run = subprocess.run(["bash", "suite.sh", "full"], cwd=tree, capture_output=True, text=True, env=env)
    assert run.returncode == 0, run.stdout
    log = out.with_suffix(".log")
    log.write_text(run.stdout)
    done = subprocess.run([sys.executable, "-I", str(HERE / "lib" / "suite_ids.py"), "collect", "unittest-verbose",
                           str(log), "--out", str(out)], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout.strip()


class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if DRIVER not in ("bash", "pwsh"):
            raise AssertionError("RUNBOOK_DRIVER must be bash or pwsh")
        if DRIVER == "pwsh" and not shutil.which("pwsh"):
            raise AssertionError("RUNBOOK_DRIVER=pwsh requires PowerShell 7")
        tmp = tempfile.TemporaryDirectory(prefix="replay-")
        cls.addClassCleanup(tmp.cleanup)
        cls.tmp = Path(tmp.name)
        cls.new_root = HERE
        # The old runner: the commit that added the plan. Its runner files are the ones of the start of the plan.
        # The plan was added under plans/test-scheduling/ and archived later; the history keeps that path.
        cls.old_commit = git(HERE, "rev-list", "--reverse", "HEAD", "--", "plans/test-scheduling/plan.md").splitlines()[0]
        cls.old_root = cls.tmp / "old-runner"
        git(HERE, "worktree", "add", "-q", "--detach", str(cls.old_root), cls.old_commit)
        cls.addClassCleanup(lambda: (git(HERE, "worktree", "remove", "--force", str(cls.old_root), check=False),
                                     git(HERE, "worktree", "prune", check=False)))
        MEASURED.update(old_commit=cls.old_commit[:12], new_commit=git(HERE, "rev-parse", "HEAD")[:12])
        cls.old = Target(cls.tmp, "old", cls.old_root, new=False)
        cls.new = Target(cls.tmp, "new", cls.new_root, new=True)
        cls.old_run, cls.old_seconds = cls.old.run(REPLAY_FIXTURE_STEP=FIXTURE_STEP)
        cls.new_run, cls.new_seconds = cls.new.run(REPLAY_FIXTURE_STEP=FIXTURE_STEP)
        MEASURED["wall_seconds"] = {"old": round(cls.old_seconds, 1), "new": round(cls.new_seconds, 1)}

    @classmethod
    def tearDownClass(cls) -> None:
        out = os.environ.get("REPLAY_OUT")
        if out:
            Path(out).write_text(json.dumps(MEASURED, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    def done(self, target: Target) -> list[str]:
        return [target.status(sid) for sid in target.steps]

    # ---- 1 ----
    def test_1_fewer_full_runs(self) -> None:
        self.assertEqual(self.old_run.returncode, 0, self.old_run.stdout + self.old_run.stderr)
        self.assertEqual(self.new_run.returncode, 0, self.new_run.stdout + self.new_run.stderr)
        self.assertEqual(self.done(self.old), ["done"] * 8)
        self.assertEqual(self.done(self.new), ["done"] * 8)
        old, new = self.old.counts(), self.new.counts()
        MEASURED["c1"] = {
            "old": {"full": self.old.runs("full"), "by": {" ".join(k): v for k, v in sorted(old.items())}},
            "new": {"full": self.new.runs("full"), "regression": self.new.runs("regression"),
                    "focused": self.new.runs("focused"), "by": {" ".join(k): v for k, v in sorted(new.items())}},
            "expected": {"old_full": 16, "new_full": 3, "new_regression": 2}}
        self.assertEqual(self.old.runs("full"), 16, f"old runner: {dict(old)}")
        self.assertEqual(self.new.runs("full"), 3, f"new runner: {dict(new)}")
        self.assertEqual(self.new.runs("regression"), 2, f"new runner: {dict(new)}")

    # ---- 2 ----
    def test_2_no_lost_test(self) -> None:
        records = self.new.records("acceptance")
        self.assertEqual(len(records), 1, self.new_run.stdout)
        acc = records[0]
        self.assertEqual((acc["result"], acc["level"]), ("pass", "full"))
        after = self.new.plan_work() / "ids" / f"{acc['tree']}-full.tsv"
        self.assertTrue(after.is_file(), "the acceptance run stored no list of test IDs")
        same = export(self.new.repo, acc["commit"], self.tmp / "same-tree")
        before = self.tmp / "ids-same.tsv"
        collect_ids(same, before)
        old_tree = export(self.old.repo, self.old.head(), self.tmp / "old-tree")
        before_old = self.tmp / "ids-old.tsv"
        collect_ids(old_tree, before_old)
        result = {}
        for name, file in (("same_tree", before), ("old_runner_head", before_old)):
            cmp_run = subprocess.run([sys.executable, "-I", str(HERE / "lib" / "suite_ids.py"), "compare", str(file),
                                      str(after)], capture_output=True, text=True)
            lines = cmp_run.stdout.splitlines()
            bad = [x for x in lines if x.split(" ")[0] in ("MISSING", "DUPLICATE", "SKIPPED", "NEW")]
            result[name] = {"exit": cmp_run.returncode, "last": lines[-1] if lines else "", "problems": len(bad)}
            self.assertEqual((cmp_run.returncode, bad), (0, []), cmp_run.stdout)
        result["acceptance_ids"] = acc["ids"]
        MEASURED["c2"] = result

    # ---- 3 ----
    def test_3_stale_evidence(self) -> None:
        acc = self.new.records("acceptance")[0]
        want = {"tree": acc["tree"], "level": "full", "command_digest": acc["command_digest"],
                "declaration_digest": acc["declaration_digest"]}

        def verdict(rows: list[dict], **change) -> str:
            work = Path(tempfile.mkdtemp(dir=self.tmp, prefix="verdict-"))
            for row in rows:
                evidence.write_record(work, {k: v for k, v in row.items() if k not in ("schema", "ts")})
            ask = dict(want, **change)
            run = subprocess.run([sys.executable, "-I", str(HERE / "lib" / "evidence.py"), "verdict", str(work),
                                  "--tree", ask["tree"], "--level", ask["level"],
                                  "--command-digest", ask["command_digest"],
                                  "--declaration-digest", ask["declaration_digest"]], capture_output=True, text=True)
            word = (run.stdout.split() or [run.stderr.strip()])[0].rstrip(":")
            self.assertEqual(run.returncode, 0 if word == "fresh" else 1, run.stdout + run.stderr)
            return word

        def tweak(**fields) -> dict:
            return dict(acc, **fields)

        earlier = tweak(tree="0" * 40, ids=dict(acc["ids"], skipped=0))
        skipped = tweak(ids=dict(acc["ids"], skipped=1))
        owed = {"kind": "owed", "tree": acc["tree"], "level": "full", "result": "pass", "contract": "c",
                "consumer": "x", "command_digest": acc["command_digest"]}
        cases = {
            "the tree": ([acc], {"tree": "1" * 40}),
            "the command": ([acc], {"command_digest": "2" * 64}),
            "the declaration": ([acc], {"declaration_digest": "3" * 64}),
            "the level": ([acc], {"level": "regression"}),
            "the result: fail": ([tweak(result="fail")], {}),
            "the result: timeout": ([tweak(result="timeout")], {}),
            "the result: skip": ([earlier, skipped], {}),
            "the exact flag": ([tweak(exact=False)], {}),
            "an owed contract check": ([acc, owed], {}),
        }
        control = verdict([acc])
        got = {name: verdict(rows, **change) for name, (rows, change) in cases.items()}
        MEASURED["c3"] = {"control": control, "changes": got,
                          "stale_or_missing": sum(1 for v in got.values() if v in ("stale", "missing")),
                          "changes_listed": len(got)}
        self.assertEqual(control, "fresh")
        for name, word in got.items():
            self.assertIn(word, ("stale", "missing"), name)

    # ---- 4 ----
    def test_4_faults(self) -> None:
        fixture = Target(self.tmp, "fault-fixture", self.new_root, new=True)
        run, _ = fixture.run(REPLAY_FIXTURE_STEP=FIXTURE_STEP, REPLAY_FIXTURE_BREAK="1")
        self.assertEqual(run.returncode, 11, run.stdout + run.stderr)
        self.assertIn("escalation check FAILED", (fixture.plan_work() / "driver.out").read_text())
        self.assertNotEqual(fixture.status(FIXTURE_STEP), "done")
        merged = git(fixture.repo, "log", "--format=%s", f"plan/{PLAN}")
        self.assertNotIn(f"merge {FIXTURE_STEP}", merged)
        self.assertEqual(fixture.status("04-d"), "done")
        later = fixture.status("06-f")
        self.assertEqual(later, "pending")
        late = Target(self.tmp, "fault-late", self.new_root, new=True)
        run, _ = late.run(REPLAY_BREAK_STEP="02-b")
        self.assertEqual(run.returncode, 13, run.stdout + run.stderr)
        found = re.search(r"CHECKPOINT FAILED: regression at ([0-9a-f]{12}); first failing merge: (\S+) ([0-9a-f]{12})",
                          run.stdout)
        self.assertTrue(found, run.stdout)
        self.assertEqual(found.group(2), "02-b")
        git(late.repo, "rev-parse", "--verify", found.group(3) + "^{commit}")
        self.assertEqual(late.status("02-b"), "done")
        MEASURED["c4"] = {
            "fixture_break": {"exit": 11, "merged": fixture.status(FIXTURE_STEP) == "done",
                              "line": "escalation check FAILED", "launches": fixture.launches()},
            "earlier_test_break": {"exit": 13, "named_merge": found.group(2), "launches": late.launches(),
                                   "regression_runs": late.runs("regression"), "gate_exit_of_breaker": "0"}}

    # ---- 5 ----
    @unittest.skipUnless(os.environ.get("REPLAY_SUITES") == "1" and not os.environ.get("REPLAY_NESTED"),
                         "criterion 5 runs with REPLAY_SUITES=1 (it takes minutes)")
    def test_5_existing_suites(self) -> None:
        env = dict(os.environ, REPLAY_NESTED="1")
        env.pop("REPLAY_SUITES", None)
        if DRIVER == "bash":
            commands = [["python3", "scripts/run_runner_tests.py", "default"],
                        ["python3", "scripts/run_runner_tests.py", "long-run"],
                        ["python3", "scripts/run_runner_tests.py", "resume"],
                        ["bash", "tests/run.sh"]]
        else:
            commands = [["bash", "tests/run-pwsh.sh"],
                        ["python3", "tests/test_runbook.py", "Runbook.test_review_repair_replay"]]
            env["RUNBOOK_DRIVER"] = "pwsh"
        rows = []
        for command in commands:
            start = time.monotonic()
            run = subprocess.run(command, cwd=HERE, capture_output=True, text=True, env=env, timeout=3600)
            tail = (run.stdout + run.stderr).strip().splitlines()[-1:] or [""]
            rows.append({"command": " ".join(command), "exit": run.returncode, "seconds": round(time.monotonic() - start),
                         "last_line": tail[0][:120]})
        MEASURED["c5"] = rows
        self.assertEqual([r["exit"] for r in rows], [0] * len(rows), json.dumps(rows, indent=1))

    # ---- 6 ----
    def test_6_old_plans_work(self) -> None:
        steps = STEPS[:4]
        results = {}
        for name, root, new in (("old", self.old_root, False), ("new", self.new_root, True)):
            target = Target(self.tmp, f"nodecl-{name}", root, new=new, declared=False, steps=steps)
            run, _ = target.run()
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            results[name] = (target, run)

        def lines(target: Target, run) -> list[str]:
            out = []
            for line in run.stdout.splitlines():
                line = line.replace(str(target.base), "BASE").replace(str(HERE), "RUNNER")
                line = line.replace(str(self.old_root), "RUNNER")
                line = re.sub(r"\b[0-9a-f]{7,40}\b", "HASH", line)
                line = re.sub(r"\d+(\.\d+)?\s*(s|sec|secs|seconds|ms)\b", "N s", line)
                out.append(line)
            return out

        old_lines, new_lines = lines(*results["old"]), lines(*results["new"])
        extra = list((collections.Counter(new_lines) - collections.Counter(old_lines)).elements())
        missing = list((collections.Counter(old_lines) - collections.Counter(new_lines)).elements())
        notice = [x for x in extra if "levels: NOTICE: no test-levels.toml" in x]
        MEASURED["c6"] = {"old_lines": len(old_lines), "new_lines": len(new_lines), "extra_lines": extra,
                          "missing_lines": missing, "notice_lines": len(notice)}
        self.assertEqual((extra, missing), (notice, []), f"extra {extra}, missing {missing}")
        self.assertEqual(len(notice), 1)
        old_ledger = results["old"][0].plan_work() / "ledger.jsonl"
        new_ledger = results["new"][0].plan_work() / "ledger.jsonl"
        report = subprocess.run([sys.executable, "-I", str(HERE / "lib" / "report.py"), "--format", "json",
                                 "--ledger", str(old_ledger), "--ledger", str(new_ledger)],
                                capture_output=True, text=True)
        self.assertEqual(report.returncode, 0, report.stderr)
        json.loads(report.stdout)
        MEASURED["c6"]["report_exit"] = report.returncode

    # ---- 10 ----
    def test_10_no_retry_that_cannot_help(self) -> None:
        # Old and new launches in the nine cases of step 03b. Each case runs on both runners.
        agent = [("worker says blocked three times", "blocked:none", "", 3, 1),
                 ("partial and no commit", "partial:none", "", 3, 1),
                 ("partial with progress, then finish", "partial:part,done:full", "", 2, 2),
                 ("timeout and no commit", "done:none:sleep", "step_timeout_minutes: 0.02\n", 3, 1),
                 ("timeout with a commit, then finish", "done:part:sleep,done:full", "step_timeout_minutes: 0.02\n", 2, 2),
                 ("done, gate fails, repair", "done:part,done:full", "", 2, 2),
                 ("no change in the second attempt", "done:part,done:none", "", 3, 2)]
        rows = []
        for runner, root in (("old", self.old_root), ("new", self.new_root)):
            with tempfile.TemporaryDirectory(prefix="cases-", dir=self.tmp) as folder:
                lab = RunnerLab(Path(folder), DRIVER, root)
                counts = []
                for i, (_, seq, loop, _, _) in enumerate(agent):
                    lab.plan(f"a{i}", [("01-x", "")], loop)
                    counts.append(lab.run(f"a{i}", FAKE_SEQ=seq)[1])
                calls = lab.tmp / "script.calls"
                lab.plan("s1", [("01-x", f"agent: script\nrun: echo x >> {calls}; exit 1\n")])
                lab.run("s1")
                counts.append(len(calls.read_text().splitlines()))
                calls2 = lab.tmp / "script2.calls"
                lab.plan("s2", [("01-x", f"agent: script\nrun: echo x >> {calls2}; exit 1\n")])
                lab.run("s2")
                lab.amend("s2", f"echo x >> {calls2}; echo made > 01-x.out")
                lab.run("s2")
                counts.append(len(calls2.read_text().splitlines()))
                rows.append((runner, counts))
        names = [a[0] for a in agent] + ["script step fails, plan unchanged", "script step fails, orchestrator amends"]
        old, new = dict(rows)["old"], dict(rows)["new"]
        # The table of step 03b and criterion 10 give 2 launches for the last case on the old runner. That cannot
        # happen: the old runner retries the failing script step 3 times before the orchestrator can amend the plan,
        # then 1 launch passes. So the measured total is 25, not 23. The record states this difference.
        table_old = [a[3] for a in agent] + [3, 2]
        expected_old = table_old[:-1] + [4]
        expected_new = [a[4] for a in agent] + [1, 2]
        MEASURED["c10"] = {"cases": names, "old": old, "new": new, "criterion_old": table_old,
                           "expected_new": expected_new, "old_total": sum(old), "new_total": sum(new),
                           "criterion_totals": [sum(table_old), sum(expected_new)]}
        self.assertEqual((old, new), (expected_old, expected_new), json.dumps(MEASURED["c10"], indent=1))
        self.assertEqual((sum(table_old), sum(old), sum(new)), (23, 25, 14))

    def test_10_retry_stats_on_a_synthetic_ledger(self) -> None:
        root = self.tmp / "stats"
        work = root / "repo" / "plan"
        (work / "logs").mkdir(parents=True)
        ledger, serial = [], [0]

        def attempt(step, number, said, seconds, commit=False, timeout=False, merged=False):
            serial[0] += 1
            aid = f"a{serial[0]}"
            ledger.append({"attempt_id": aid, "step": step, "attempt": number, "agent": "claude",
                           "seconds": seconds, "commit": commit})
            ledger.append({"kind": "outcome", "attempt_id": aid, "launched": True, "worker_timeout": timeout,
                           "disposition": "merged" if merged else "failed", "elapsed_seconds": seconds})
            (work / "logs" / f"{step}-20261201T0000{serial[0]:02d}.json").write_text(
                json.dumps({"result": f"STEP-RESULT: {step} {said}" if said else "no result line"}))

        hour = 3600
        attempt("s1", 1, "blocked", hour)                       # a stop. The next attempt merged: one merge lost.
        attempt("s1", 2, "done", hour, merged=True)
        attempt("s2", 1, "partial", 2 * hour)                   # a stop. Two attempts are not started.
        attempt("s2", 2, "done", hour)
        attempt("s2", 3, "done", hour)
        attempt("s3", 1, "", 3 * hour, timeout=True)            # a stop. One attempt is not started.
        attempt("s3", 2, "done", hour)
        attempt("s4", 1, "partial", hour, commit=True)          # progress: no stop
        attempt("s4", 2, "done", hour, merged=True)
        attempt("s5", 1, "", 2)                                 # under 5 seconds: no stop
        attempt("s5", 2, "done", hour, merged=True)
        attempt("s6", 1, "done", 600)                           # the gate failed: no stop
        attempt("s6", 2, "done", 600, merged=True)
        (work / "ledger.jsonl").write_text("".join(json.dumps(r) + "\n" for r in ledger))
        tool = HERE / "plans" / "archive" / "test-scheduling" / "tools" / "retry_stats.py"
        run = subprocess.run([sys.executable, "-I", str(tool), str(root)], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        out = run.stdout
        rows = {}
        for line in out.splitlines():
            m = re.match(r"\s+(worker [\w ,]+?)\s+n=\s*(\d+) next merged=\s*(\d+) next failed=\s*(\d+) "
                         r"no next attempt=\s*(\d+)", line)
            if m:
                rows[m[1]] = tuple(int(x) for x in m.groups()[1:])
        expected_rows = {"worker said blocked": (1, 1, 0, 0), "worker said partial": (2, 1, 1, 0),
                         "worker timeout": (1, 0, 1, 0), "worker ran under 5 seconds": (1, 1, 0, 0),
                         "worker finished, driver gate failed": (4, 1, 1, 2)}
        self.assertEqual(rows, expected_rows, out)
        want = "attempts not started=4 hours not spent=4.0 merges by a worker lost=1"
        self.assertIn(want, out)
        self.assertEqual(out.count("lost merge:"), 1)
        MEASURED["c10_table3"] = {"expected": want, "measured": [x.strip() for x in out.splitlines() if "not started" in x][0],
                                  "table1": {k: list(v) for k, v in rows.items()}, "expected_table1":
                                  {k: list(v) for k, v in expected_rows.items()}}


class RunnerLab(retry_cases.Lab):
    """The lab of test_retry_policy.py, with the driver of a chosen runner root."""

    def __init__(self, tmp: Path, driver: str, root: Path):
        self.root = root
        super().__init__(tmp, driver)

    def command(self, plan):
        return driver_command(self.root, self.repo, plan)

    def amend(self, plan: str, new_run: str) -> None:
        """The orchestrator amends the plan, reopens the step and resets its attempts."""
        pwt = self.pdir(plan) / "worktrees" / "_plan"
        f = pwt / "plans" / plan / "steps" / "01-x.md"
        lines = []
        for line in f.read_text().splitlines():
            if line.startswith("status:"):
                line = "status: pending"
            elif line.startswith("run:"):
                line = f"run: {new_run}"
            lines.append(line)
        f.write_text("\n".join(lines) + "\n")
        self.git("add", "-A", cwd=pwt)
        self.git("commit", "-q", "-m", f"amend {plan}", cwd=pwt)
        (self.pdir(plan) / "attempts" / "01-x").unlink(missing_ok=True)
        self.git("worktree", "remove", "--force", str(self.pdir(plan) / "worktrees" / "01-x"))
        self.git("branch", "-q", "-D", f"step/{plan}/01-x")
        (self.pdir(plan) / "base" / "01-x").unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)

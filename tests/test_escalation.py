#!/usr/bin/env python3
"""Run me when: I changed the owed check before the merge in ralph-looper, ralph-looper.ps1 or lib/usage.py.

Tests that both drivers run the level that a step owes before the merge (design: plans/archive/test-scheduling/design.md,
"The schedule"). Scratch repositories, a fake agent, no model, no network. For each driver it runs these cases and counts
worker launches, gate runs and level runs (the level commands append one word to a counter file):

  nothing owed          1 launch, 1 gate, 0 level runs
  group regression      a path of an `escalate` rule with level regression: the regression commands run one time
  group full            a path of a rule with level full: the full commands run
  planner test_level    `test_level: regression` and `test_level: full` in the step front matter
  declaration change    the worker changes test-levels.toml: the full level runs, with the commands of the plan commit
  rule removed          the worker copy of the declaration has no rule and weak commands: the plan commit rules rule
  worker test_level     the worker adds test_level to its step file: the attempt fails at the contract check
  lost test             compare_ids: a missing test ID fails the attempt at the stage escalation, nothing is merged
  new duplicate         a new duplicate ID fails
  new skip              a test that passed and is skipped now fails
  retired with owner    a removed ID with a retained owner in retired-tests.tsv passes
  unknown IDs           an unreadable list of IDs fails
  new IDs               a new ID passes, the base tree runs one time
  fresh base            the second attempt of a step uses the fresh record of the base tree
  no declaration        the target runs as before, with one notice for the run
  invalid declaration   no worker starts (exit 11)
  capability            `test-levels`

Usage: test_escalation.py [--driver bash|pwsh|both]
Needs git, bash, flock, python3 and, for the PowerShell driver, pwsh. Costs no tokens."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "lib"))
import levels  # noqa: E402

# The scratch repositories commit with this identity; a CI runner has no global git identity.
for _k, _v in (("GIT_AUTHOR_NAME", "t"), ("GIT_AUTHOR_EMAIL", "t@example.com"),
               ("GIT_COMMITTER_NAME", "t"), ("GIT_COMMITTER_EMAIL", "t@example.com")):
    os.environ.setdefault(_k, _v)

AGENT = r"""#!/usr/bin/env bash
cat > /dev/null
echo "$RALPH_STEP" >> "$CASE_DIR/launches"
n=$(( $(cat "$CASE_DIR/launch-$RALPH_STEP" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$CASE_DIR/launch-$RALPH_STEP"
echo "done by fake agent" > "$RALPH_STEP.out"
# CASE_WRITE: entries path=text separated by |. The text is read with printf %b. CASE_WRITE_L2 is for launch 2 and later.
w="${CASE_WRITE:-}"
if [ "$n" -ge 2 ] && [ -n "${CASE_WRITE_L2:-}" ]; then w="$CASE_WRITE_L2"; fi
IFS='|' read -r -a entries <<< "$w"
for e in "${entries[@]}"; do
  [ -n "$e" ] || continue
  mkdir -p "$(dirname "${e%%=*}")"; printf '%b' "${e#*=}" > "${e%%=*}"
done
if [ -n "${CASE_ADD_TEST_LEVEL:-}" ]; then sed -i "s/^gate:/test_level: regression\ngate:/" "plans/${RALPH_PLAN}/steps/${RALPH_STEP}.md"; fi
git add -A && git commit -q -m "fake: ${RALPH_STEP}"
printf '{"result":"STEP-RESULT: %s done","total_cost_usd":0.01,"num_turns":1,"usage":{"input_tokens":1,"output_tokens":1}}\n' "$RALPH_STEP"
"""

IDS = "pass\tt1\npass\tt2\npass\tt3\n"


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def declaration(count: Path, weak: bool = False, rules: bool = True) -> str:
    full = ['"true"'] if weak else [f'"echo full1 >> {count}"', f'"echo full2 >> {count}"']
    text = ("schema_version = 1\n\n[levels.regression]\n" + f'commands = ["echo regression >> {count}"]\n'
            "timeout_minutes = 1\n\n[levels.full]\n" + f"commands = [{', '.join(full)}]\n"
            'timeout_minutes = 1\nids = "lines:ids.txt"\n')
    if rules:
        text += ('\n[[escalate]]\nreason = "shared fixtures"\npaths = ["fixtures/**"]\nlevel = "regression"\n'
                 '\n[[escalate]]\nreason = "infrastructure"\npaths = ["infra/**"]\nlevel = "full"\n'
                 '\n[[escalate]]\nreason = "id sensitive"\npaths = ["ids.txt"]\nlevel = "full"\ncompare_ids = true\n')
    return text


class Scratch:
    """One scratch repository, one plan for each case, and a way to start one driver."""

    def __init__(self, driver: str, tmp: Path, with_declaration: bool = True, text: str = ""):
        self.driver, self.tmp = driver, tmp
        self.repo, self.work, self.case = tmp / "demo", tmp / "work", tmp / "case"
        self.case.mkdir()
        self.count = self.case / "levels.count"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "ids.txt").write_text(IDS)
        if with_declaration:
            (self.repo / "test-levels.toml").write_text(text or declaration(self.count))
        agent = tmp / "agent.sh"
        agent.write_text(AGENT)
        self.agent = agent

    def plan(self, name, steps, touches=(), front="", loop="", retired=""):
        """steps: list of step ids. Each step touches <id>.out and TOUCHES."""
        d = self.repo / "plans" / name
        (d / "steps").mkdir(parents=True)
        (d / "goal.md").write_text("# goal\n")
        (d / "plan.md").write_text('---\ngist: "Read me when: test"\n---\n# plan\n')
        (d / "loop.yaml").write_text(loop + "max_attempts: 1\ngate_shell: bash\n")   # the first key wins
        previous = ""
        for sid in steps:
            lines = "".join(f"  - {t}\n" for t in (f"{sid}.out", *touches))
            (d / "steps" / f"{sid}.md").write_text(
                f"---\nid: {sid}\nstatus: pending\ndepends_on: [{previous}]\ntouches:\n{lines}lane: none\n"
                f"gate: test -f {sid}.out\n{front}---\n# {sid}\n")
            previous = sid
        if retired:
            (d / "retired-tests.tsv").write_text(retired)

    def commit(self):
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "plans")

    def command(self, plan, *flags):
        if self.driver == "bash":
            return [str(HERE / "ralph-looper"), "--repo", str(self.repo), "--plan", plan, *flags]
        flags = [("-" + f[2:].title().replace("-", "")) if f.startswith("--") else f for f in flags]
        return ["pwsh", "-NoProfile", "-File", str(HERE / "ralph-looper.ps1"), "-Repo", str(self.repo),
                "-Plan", plan, *flags]

    def run(self, plan, write="", write2="", add_level=False, timeout=600):
        env = {k: v for k, v in os.environ.items() if not k.startswith("AGENT_CMD") and k != "LOCAL_AGENT_CMD"}
        env.update(RALPH_WORK=str(self.work), AGENT_CMD=f"bash {self.agent}", RALPH_AGENT="claude", SLEEP_SECS="0",
                   CASE_DIR=str(self.case), CASE_WRITE=write, CASE_WRITE_L2=write2,
                   GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t",
                   GIT_COMMITTER_EMAIL="t@example.com")
        if add_level:
            env["CASE_ADD_TEST_LEVEL"] = "1"
        for f in ("launches", "levels.count"):
            (self.case / f).unlink(missing_ok=True)
        for f in self.case.glob("launch-*"):
            f.unlink()
        return subprocess.run(self.command(plan), capture_output=True, text=True, env=env, timeout=timeout)

    def plan_work(self, plan) -> Path:
        return self.work / "demo" / plan

    def jsonl(self, plan, name) -> list:
        f = self.plan_work(plan) / name
        return [json.loads(x) for x in f.read_text().splitlines() if x.strip()] if f.exists() else []

    def launches(self) -> int:
        f = self.case / "launches"
        return len(f.read_text().split()) if f.exists() else 0

    def levels_run(self) -> list:
        return self.count.read_text().split() if self.count.exists() else []

    def gates(self, plan) -> list:
        return [r for r in self.jsonl(plan, "evidence.jsonl") if r["kind"] == "gate"]

    def escalations(self, plan, role="step") -> list:
        return [r for r in self.jsonl(plan, "evidence.jsonl") if r["kind"] == "escalation" and r["role"] == role]

    def outcomes(self, plan) -> list:
        return [r for r in self.jsonl(plan, "ledger.jsonl") if r.get("kind") == "outcome"]

    def output(self, plan) -> str:
        f = self.plan_work(plan) / "driver.out"
        return f.read_text() if f.exists() else ""

    def merged(self, plan, path) -> str:
        return subprocess.run(["git", "show", f"plan/{plan}:{path}"], cwd=self.repo, capture_output=True,
                              text=True).stdout


def expect(s: Scratch, plan, r, code, launches, gates, runs, desc):
    check(r.returncode == code, f"{desc}: exit {r.returncode}, expected {code}\n{r.stdout}{r.stderr}")
    check(s.launches() == launches, f"{desc}: {s.launches()} worker launches, expected {launches}")
    check(len(s.gates(plan)) == gates, f"{desc}: {len(s.gates(plan))} gate runs, expected {gates}")
    check(s.levels_run() == runs, f"{desc}: level runs {s.levels_run()}, expected {runs}")


def esc_record(s, plan, level, rule, result="pass"):
    recs = s.escalations(plan)
    check(len(recs) >= 1, f"{plan}: no escalation record")
    rec = recs[-1]
    check(rec["level"] == level and rec["result"] == result and rec["rule"] == rule,
          f"{plan}: escalation record wrong: {rec}")
    check(rec["plan"] == plan and rec["step"] == "01-x" and rec["schema"] == 1 and rec["ts"], f"{plan}: {rec}")
    check(len(rec["commands"]) >= 1 and all(isinstance(c["ms"], int) for c in rec["commands"]), f"{plan}: {rec}")
    check(str(HERE) not in json.dumps(rec) and "/tmp" not in json.dumps(rec), f"{plan}: a record has a path")
    return rec


def case_nothing(s):
    s.plan("nothing", ["01-x"])
    s.commit()
    r = s.run("nothing")
    expect(s, "nothing", r, 0, 1, 1, ["full1", "full2"], "nothing owed")
    check(not s.escalations("nothing"), "nothing owed: an escalation record exists")


def case_group_regression(s):
    s.plan("greg", ["01-x"], touches=["fixtures/a.txt"])
    s.commit()
    r = s.run("greg", write="fixtures/a.txt=one\\n")
    expect(s, "greg", r, 0, 1, 1, ["regression", "full1", "full2"], "regression group")
    rec = esc_record(s, "greg", "regression", "shared fixtures")
    check(rec["exact"] is True and rec["role"] == "step" and rec["kind"] == "escalation", f"record: {rec}")
    data = levels.load(s.repo / "test-levels.toml")
    check(rec["command_digest"] == levels.commands_digest(data["levels"]["regression"]), "command digest wrong")
    check(rec["declaration_digest"] == hashlib.sha256((s.repo / "test-levels.toml").read_bytes()).hexdigest(),
          "declaration digest wrong")
    check("check-01-x-regression.out" in " ".join(p.name for p in (s.plan_work("greg") / "logs").iterdir()),
          "no log of the regression level")
    check("escalation check passed (regression level, rule shared fixtures)" in s.output("greg"), "no result line")
    check(s.merged("greg", "fixtures/a.txt") == "one\n", "the work did not merge")


def case_group_full(s):
    s.plan("gfull", ["01-x"], touches=["infra/x.txt"])
    s.commit()
    r = s.run("gfull", write="infra/x.txt=one\\n")
    expect(s, "gfull", r, 0, 1, 1, ["full1", "full2"] * 2, "full group")
    rec = esc_record(s, "gfull", "full", "infrastructure")
    check(rec["ids"] and rec["ids"]["passed"] == 3 and rec["ids"]["failed"] == 0, f"ids wrong: {rec['ids']}")
    check(not s.escalations("gfull", "base"), "a base run without compare_ids")


def case_planner_level(s):
    for level, runs in (("regression", ["regression", "full1", "full2"]), ("full", ["full1", "full2"] * 2)):
        name = f"pl-{level}"
        s.plan(name, ["01-x"], front=f"test_level: {level}\n")
        s.commit()
        r = s.run(name)
        expect(s, name, r, 0, 1, 1, runs, f"planner test_level {level}")
        esc_record(s, name, level, "test_level")


def case_declaration_change(s):
    s.plan("decl", ["01-x"], touches=["test-levels.toml"])
    s.commit()
    weak = declaration(s.count, weak=True)
    r = s.run("decl", write="test-levels.toml=" + weak.replace("\n", "\\n"))
    expect(s, "decl", r, 0, 1, 1, ["full1", "full2"], "declaration change")
    esc_record(s, "decl", "full", "declaration-changed")


def case_rule_removed(s):
    s.plan("rule", ["01-x"], touches=["test-levels.toml", "fixtures/b.txt"])
    s.commit()
    weak = declaration(s.count, weak=True, rules=False)
    r = s.run("rule", write="test-levels.toml=" + weak.replace("\n", "\\n") + "|fixtures/b.txt=two\\n")
    expect(s, "rule", r, 0, 1, 1, ["full1", "full2"], "worker copy of the declaration")
    esc_record(s, "rule", "full", "declaration-changed")


def case_worker_level(s):
    s.plan("wlevel", ["01-x"])
    s.commit()
    r = s.run("wlevel", add_level=True)
    expect(s, "wlevel", r, 11, 1, 0, [], "worker changes test_level")
    out = s.outcomes("wlevel")[-1]
    check(out["stage"] == "contract" and "test_level" in out["changed_keys"], f"outcome wrong: {out}")
    check(not s.escalations("wlevel"), "a record for a contract failure")


def fails(s, plan, text, runs=4, **kw):
    """A compare_ids case that fails at the stage escalation. Nothing is merged."""
    r = s.run(plan, **kw)
    expect(s, plan, r, 11, 1, 1, ["full1", "full2"] * (runs // 2), plan)
    rec = esc_record(s, plan, "full", "id sensitive", "fail")
    check(rec["compare"]["result"] in ("different", "unknown"), f"{plan}: compare wrong: {rec['compare']}")
    out = s.outcomes(plan)[-1]
    check(out["stage"] == "escalation" and out["gate"] == "pass", f"{plan}: outcome wrong: {out}")
    check(f"escalation check FAILED (full level, rule id sensitive: {text}" in s.output(plan)
          and "logs/check-01-x-full.out" in s.output(plan), f"{plan}: result line wrong\n{s.output(plan)}")
    check(s.merged(plan, "ids.txt") == IDS and not s.merged(plan, "01-x.out"), f"{plan}: failed work merged")
    return rec


def case_lost(s):
    s.plan("lost", ["01-x"], touches=["ids.txt"])
    s.commit()
    fails(s, "lost", "test IDs differ (MISSING t2)", write="ids.txt=pass\\tt1\\npass\\tt3\\n")
    log = (s.plan_work("lost") / "logs" / "check-01-x-full.out").read_text()
    check("MISSING t2" in log, "the log has no compare result")


def case_duplicate(s):
    s.plan("dup", ["01-x"], touches=["ids.txt"])
    s.commit()
    fails(s, "dup", "test IDs differ (DUPLICATE t3", write="ids.txt=" + IDS.replace("\n", "\\n").replace("\t", "\\t") + "pass\\tt3\\n")


def case_skip(s):
    s.plan("skip", ["01-x"], touches=["ids.txt"])
    s.commit()
    fails(s, "skip", "test IDs differ (SKIPPED t3", write="ids.txt=pass\\tt1\\npass\\tt2\\nskip\\tt3\\n")


def case_unknown(s):
    s.plan("unk", ["01-x"], touches=["ids.txt"])
    s.commit()
    rec = fails(s, "unk", "unknown IDs of the step tree", runs=2, write="ids.txt=\\n")
    check(rec["ids"] is None, "unknown IDs must be null")


def case_retired(s):
    s.plan("ret", ["01-x"], touches=["ids.txt"], retired="id\towner_id\treason\nt2\tt1\tcovered by t1\n")
    s.commit()
    r = s.run("ret", write="ids.txt=pass\\tt1\\npass\\tt3\\n")
    expect(s, "ret", r, 0, 1, 1, ["full1", "full2"] * 3, "retired test with an owner")
    check(s.escalations("ret")[-1]["compare"]["result"] == "equal", "retired: compare result wrong")


def case_new_ids(s):
    s.plan("new", ["01-x"], touches=["ids.txt"])
    s.commit()
    r = s.run("new", write="ids.txt=" + IDS.replace("\n", "\\n").replace("\t", "\\t") + "pass\\tt4\\n")
    expect(s, "new", r, 0, 1, 1, ["full1", "full2"] * 3, "new ID")
    rec = esc_record(s, "new", "full", "id sensitive")
    base = s.escalations("new", "base")
    check(rec["compare"]["result"] == "equal" and rec["compare"]["base_fresh"] is False and len(base) == 1
          and base[0]["tree"] != rec["tree"] and base[0]["result"] == "pass", f"new IDs: {rec} {base}")
    check(len(rec["compare"]["base_ms"]) == 2 and len(rec["compare"]["step_ms"]) == 2, "command times missing")
    check(rec["ids"]["passed"] == 4, f"ids wrong: {rec['ids']}")
    check(not list((s.plan_work("new") / "escalation").glob("*")), "a base worktree is left")


def case_fresh_base(s):
    s.plan("fresh", ["01-x"], touches=["ids.txt"], loop="max_attempts: 2\n")
    s.commit()
    r = s.run("fresh", write="ids.txt=pass\\tt1\\npass\\tt3\\n", write2="ids.txt=" + IDS.replace("\n", "\\n").replace("\t", "\\t") + "pass\\tt4\\n")
    expect(s, "fresh", r, 0, 2, 2, ["full1", "full2"] * 4, "fresh base")
    first, second = s.escalations("fresh")
    check(first["result"] == "fail" and second["result"] == "pass", f"records wrong: {first} {second}")
    check(first["compare"]["base_fresh"] is False and second["compare"]["base_fresh"] is True, "base not reused")
    check(len(s.escalations("fresh", "base")) == 1, "the base tree ran more than one time")
    out = [o["stage"] for o in s.outcomes("fresh")]
    check(out == ["escalation", "merge"], f"outcome stages wrong: {out}")


def case_no_declaration(tmp, driver):
    root = tmp / "none"
    root.mkdir()
    s = Scratch(driver, root, with_declaration=False)
    s.plan("nofile", ["01-x", "02-y"], touches=["infra/x.txt"])
    s.commit()
    r = s.run("nofile", write="infra/x.txt=one\\n")
    expect(s, "nofile", r, 0, 2, 2, [], "no declaration")
    check(s.output("nofile").count("levels: NOTICE: no test-levels.toml at ") == 1, f"notice count wrong\n{s.output('nofile')}")
    check("The plan head is NOT ACCEPTED by the driver." in s.output("nofile"), "notice text wrong")
    check(not s.escalations("nofile"), "a record without a declaration")


def case_invalid(tmp, driver):
    root = tmp / "bad"
    root.mkdir()
    s = Scratch(driver, root, text='schema_version = 1\n[levels.full]\ncommands = []\nunknown = 1\n')
    s.plan("bad", ["01-x"])
    s.commit()
    r = s.run("bad")
    expect(s, "bad", r, 11, 0, 0, [], "invalid declaration")
    check("LEVELS FAILED: no worker started" in s.output("bad") and "unknown key 'unknown'" in s.output("bad"),
          f"invalid declaration: message wrong\n{s.output('bad')}")


def capability(s):
    r = subprocess.run(s.command("nothing", "--capabilities"), capture_output=True, text=True)
    check("test-levels" in r.stdout.split(), f"capability missing: {r.stdout}")


def run_driver(driver: str) -> None:
    tmp = Path(tempfile.mkdtemp(prefix="escalation-test-"))
    try:
        s = Scratch(driver, tmp)
        for case in (case_nothing, case_group_regression, case_group_full, case_planner_level, case_declaration_change,
                     case_rule_removed, case_worker_level, case_lost, case_duplicate, case_skip, case_unknown,
                     case_retired, case_new_ids, case_fresh_base, capability):
            print(f"  [{driver}] {case.__name__}", flush=True)
            case(s)
        for case in (case_no_declaration, case_invalid):
            print(f"  [{driver}] {case.__name__}", flush=True)
            case(tmp, driver)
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

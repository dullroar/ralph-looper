#!/usr/bin/env python3
"""Run me when: I changed lib/report.py or the ledger fields in lib/usage.py.
Tests the route report and the attempt records with ledger fixtures. Needs only python3.

The driver tests use one more mode:
  test_report.py --check-outcome LEDGER STEP [key=JSON]...
It checks the last outcome record of STEP, and the identity rules of all records in the ledger."""
import json
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent.parent
REPORT = HERE / "lib" / "report.py"
USAGE = HERE / "lib" / "usage.py"


def check_outcome(ledger: str, step: str, expected: list[str]) -> int:
    text = pathlib.Path(ledger).read_text(encoding="utf-8")
    rows = [json.loads(line) for line in text.splitlines() if line.strip()]
    starts = [r["attempt_id"] for r in rows if r.get("kind") == "start"]
    outcomes = [r for r in rows if r.get("kind") == "outcome"]
    ids = [r["attempt_id"] for r in outcomes]
    problems = []
    if len(starts) != len(set(starts)) or len(ids) != len(set(ids)):
        problems.append("an attempt_id is not unique")
    if any(r["launched"] and r["attempt_id"] not in starts for r in outcomes):
        problems.append("a launched outcome has no start record")
    if any("/" in json.dumps(r) for r in outcomes):
        problems.append("an outcome record has a path")
    mine = [r for r in outcomes if r["step"] == step]
    if not mine:
        problems.append("no outcome record for " + step)
    else:
        last = mine[-1]
        for pair in expected:
            key, value = pair.split("=", 1)
            if key not in last and json.loads(value) is not None or last.get(key) != json.loads(value):
                problems.append(f"{key}: expected {value}, got {json.dumps(last.get(key))}")
        # the launch and gate lines of a launched attempt have the same identity
        if last["launched"]:
            linked = [r for r in rows if r.get("attempt_id") == last["attempt_id"] and not r.get("kind")]
            if last["disposition"] != "limit" and len(linked) != 1:
                problems.append("the launch line does not have the attempt_id")
            gates = [r for r in rows if r.get("kind") == "gate" and r.get("attempt_id") == last["attempt_id"]]
            if (last["gate"] != "none") != (len(gates) == 1):
                problems.append("the gate line does not match the outcome")
    for p in problems:
        print("outcome check:", p)
    return 1 if problems else 0


if len(sys.argv) > 1 and sys.argv[1] == "--check-outcome":
    sys.exit(check_outcome(sys.argv[2], sys.argv[3], sys.argv[4:]))


def run(*args):
    return subprocess.run([sys.executable, "-I", str(REPORT), *args], capture_output=True, text=True)


def run_line(step, route, attempt, gate="none", secs=10, usd=0.5, model="m1", **extra):
    r = {"step": step, "agent": route, "route": route, "attempt": attempt, "gate": gate, "seconds": secs,
         "model_reported": model, "tok_fresh_in": 10, "tok_cache_read": 90, "tok_out": 5, "cost_usd": usd}
    r.update(extra)
    return json.dumps(r)


def gate_line(step, route, attempt, gate):
    return json.dumps({"kind": "gate", "step": step, "route": route, "attempt": attempt, "gate": gate})


def check(cond, msg):
    if not cond:
        print("FAIL:", msg)
        sys.exit(1)


with tempfile.TemporaryDirectory() as d:
    d = pathlib.Path(d)
    led = d / "plan-a" / "ledger.jsonl"
    led.parent.mkdir()
    old = json.dumps({"step": "00-old", "agent": "claude", "seconds": 7, "model_reported": "m1", "cost_usd": 0.1})
    lines = [
        old,
        run_line("01-a", "claude", 1), gate_line("01-a", "claude", 1, "pass"),
        run_line("02-b", "claude", 1), gate_line("02-b", "claude", 1, "fail"),
        run_line("02-b", "claude", 2), gate_line("02-b", "claude", 2, "pass"),
        run_line("03-c", "codex", 1, usd=None, model="m2"), gate_line("03-c", "codex", 1, "pass"),
        run_line("04-s", "script", 1, usd=0.0, model="-"), gate_line("04-s", "script", 1, "pass"),
        "{not json",
    ]
    led.write_text("\n".join(lines) + "\n")

    r = run("--ledger", str(led), "--format", "json")
    check(r.returncode == 0, "json run failed: " + r.stderr)
    data = json.loads(r.stdout)
    check(data["malformed_lines"] == 1, "malformed line not counted")
    rows = {(x["route"], x["model"]): x for x in data["rows"]}
    c = rows[("claude", "m1")]
    check(c["steps"] == 3 and c["attempts"] == 4, f"claude steps/attempts wrong: {c}")
    check(c["first_attempts_with_gate"] == 2 and c["first_pass_rate"] == 0.5, f"first-pass rate wrong: {c}")
    check(c["seconds_total"] == 37, f"seconds total wrong: {c}")
    check(c["tokens_in"] == 300 and c["tokens_out"] == 15, f"tokens wrong: {c}")
    check(abs(c["usd"] - 1.6) < 1e-9, f"usd wrong: {c}")
    x = rows[("codex", "m2")]
    check(x["usd"] is None and x["first_pass_rate"] == 1.0, f"codex row wrong: {x}")

    r = run("--ledger", str(led), "--format", "md")
    check(r.returncode == 0 and "not reported" in r.stdout and "malformed lines skipped: 1" in r.stdout, "md output wrong")
    check(str(d) not in r.stdout, "output shows a path")
    r = run("--ledger", str(led), "--format", "tsv", "--by", "plan")
    check(r.returncode == 0 and r.stdout.splitlines()[0].startswith("plan\troute"), "tsv header wrong")
    check("plan-a" in r.stdout, "--by plan missing")

    r = run("--ledger", str(led), "--strict")
    check(r.returncode == 2, "--strict must exit 2 on a malformed line")
    r = run("--ledger", str(d / "missing.jsonl"))
    check(r.returncode == 2, "missing file must exit 2")

    r = run("--work", str(d), "--format", "json")
    check(r.returncode == 0 and json.loads(r.stdout)["rows"], "--work discovery failed")
    r = run("--work", str(d / "nope"))
    check(r.returncode == 2, "missing work dir must exit 2")


def record(ledger, *args):
    r = subprocess.run([sys.executable, "-I", str(USAGE), "--ledger", str(ledger), *args],
                       capture_output=True, text=True)
    check(r.returncode == 0, "usage.py failed: " + r.stderr)
    return r.stdout.strip()


def legacy_view(ledger):
    """The run fields and the run table. Attempt records must not change them."""
    keys = ("route", "model", "steps", "attempts", "first_attempts_with_gate", "first_pass_rate",
            "seconds_total", "seconds_median", "tokens_in", "tokens_out", "usd")
    data = json.loads(run("--ledger", str(ledger), "--format", "json").stdout)
    view = [[{k: r[k] for k in keys} for r in data["rows"] if r["attempts"]]]
    return view + [run("--ledger", str(ledger), "--format", f).stdout.split("\n\n")[0].strip() for f in ("md", "tsv")]


# the legacy fields must not change when the same ledger also has start and outcome records
with tempfile.TemporaryDirectory() as d:
    led = pathlib.Path(d) / "ledger.jsonl"
    legacy = [
        json.dumps({"step": "00-old", "agent": "claude", "seconds": 7, "cost_usd": 0.1}),
        run_line("01-a", "claude", 1), gate_line("01-a", "claude", 1, "pass"),
        run_line("02-b", "codex", 1, model="m2"), gate_line("02-b", "codex", 1, "fail"),
    ]
    led.write_text("\n".join(legacy) + "\n")
    before = legacy_view(led)

    common = ("--step", "01-a", "--route", "claude", "--attempt", "1")
    first = record(led, "--record", "start", *common)
    record(led, "--record", "outcome", *common, "--attempt-id", first, "--stage", "scope",
           "--disposition", "failed", "--gate", "pass", "--gate-exit", "0", "--gate-timeout", "false",
           "--worker-exit", "0", "--worker-timeout", "false", "--elapsed", "3")
    second = record(led, "--record", "start", *common)  # the same attempt number after a reset
    check(first and second and first != second, "attempt identity is not unique")
    record(led, "--record", "outcome", "--step", "03-op", "--route", "operator", "--attempt", "1",
           "--launched", "false", "--stage", "operator", "--disposition", "wait")
    after = legacy_view(led)
    check(before == after, "start and outcome records changed a legacy report")

    rows = [json.loads(x) for x in led.read_text().splitlines()]
    wait = rows[-1]
    check(wait["launched"] is False and wait["worker_exit"] is None and wait["worker_timeout"] is None
          and wait["gate_exit"] is None and wait["gate_timeout"] is None and wait["elapsed_seconds"] is None,
          f"unknown facts must stay null: {wait}")
    check(not any(r.get("kind") == "outcome" and r["attempt_id"] == second for r in rows),
          "an interrupted attempt must have no outcome")

    # an interrupted writer left a partial line: the next record starts on a new line
    with led.open("a") as f:
        f.write('{"partial":')
    record(led, "--record", "start", *common)
    check(json.loads(led.read_text().splitlines()[-1])["kind"] == "start", "record joined to a partial line")


# ---- attempt evidence: first gate passes, merges and unknown outcomes ----
def rec(kind, aid, step, route, attempt=1, launched=True, **extra):
    return json.dumps({"kind": kind, "attempt_id": aid, "step": step, "route": route, "attempt": attempt,
                       "launched": launched, **extra})


def launch(aid, step, route, disposition, gate="pass", attempt=1, model="m1", stage="merge"):
    """All lines of one launch, as the driver writes them. disposition None: interrupted after the start."""
    lines = [rec("start", aid, step, route, attempt)]
    if disposition is None:
        return lines
    lines.append(run_line(step, route, attempt, model=model, attempt_id=aid))
    lines.append(json.dumps({"kind": "gate", "attempt_id": aid, "step": step, "route": route, "attempt": attempt,
                             "gate": gate}))
    lines.append(rec("outcome", aid, step, route, attempt, stage=stage, disposition=disposition, gate=gate))
    return lines


def no_launch(aid, step, route, stage, disposition):
    return rec("outcome", aid, step, route, launched=False, stage=stage, disposition=disposition, gate="none")


def report(*ledgers, by=""):
    args = [x for led in ledgers for x in ("--ledger", str(led))] + (["--by", by] if by else [])
    r = run(*args, "--format", "json")
    check(r.returncode == 0, "report failed: " + r.stderr)
    data = json.loads(r.stdout)
    return {(x["route"], x["model"]): x for x in data["rows"]}, data["totals"]


def expect(got, what, **want):
    wrong = {k: (got.get(k), v) for k, v in want.items() if got.get(k) != v}
    check(not wrong, f"{what}: (got, expected) {wrong}")


def tables(form, *ledgers):
    r = run(*[x for led in ledgers for x in ("--ledger", str(led))], "--format", form)
    check(r.returncode == 0, "report failed: " + r.stderr)
    out = []
    for block in r.stdout.strip().split("\n\n"):
        lines = block.splitlines()
        if form == "md":
            lines = [x.strip("| ").replace(" | ", "\t") for x in lines if not x.startswith("| ---")]
        out.append([x.split("\t") for x in lines])
    return out[:3]   # runs, attempt evidence, totals. The early-stop tables are tested below.


with tempfile.TemporaryDirectory() as d:
    d = pathlib.Path(d)
    one, two = d / "plan-a" / "ledger.jsonl", d / "plan-b" / "ledger.jsonl"
    one.parent.mkdir()
    two.parent.mkdir()
    one.write_text("\n".join([
        run_line("00-old", "claude", 1), gate_line("00-old", "claude", 1, "pass"),
        # a gate pass, then a scope rejection. After a reset, attempt number 1 repeats and merges.
        *launch("r1", "01-a", "claude", "failed", stage="scope"),
        *launch("r2", "01-a", "claude", "merged"),
        # an interrupted launch, then a merge
        *launch("i1", "02-b", "claude", None),
        *launch("i2", "02-b", "claude", "merged"),
        # a fallback to another route
        *launch("f1", "03-c", "local", "failed", gate="fail", model="m-l", stage="gate"),
        *launch("f2", "03-c", "codex", "merged", attempt=2, model="m2"),
        # an operator step that waits two times, then passes
        no_launch("o1", "04-op", "operator", "operator", "wait"),
        no_launch("o2", "04-op", "operator", "operator", "wait"),
        no_launch("o3", "04-op", "operator", "merge", "merged"),
        no_launch("n1", "05-d", "local", "route", "unavailable"),
        no_launch("s1", "05-d", "claude", "setup", "failed"),
        *launch("u1", "05-d", "claude", "unconfirmed"),
    ]) + "\n")
    two.write_text("\n".join(launch("p1", "01-a", "claude", "merged")) + "\n")  # the same step ID

    rows, totals = report(one, two)
    expect(rows[("claude", "m1")], "claude", steps=5, attempts=6, launches=6, tracked_launches=5,
           legacy_launches=1, incomplete_outcomes=0, unconfirmed_outcomes=1, unknown_outcomes=2,
           first_launches=4, first_gate_observed=4, first_gate_passes=4, first_gate_pass_rate=1.0,
           first_merge_known=2, first_merges=1, first_merge_rate=0.5, merged_steps=3)
    expect(rows[("claude", "-")], "interrupted", steps=0, attempts=0, launches=1, incomplete_outcomes=1,
           unknown_outcomes=1, first_launches=1, first_gate_observed=0, first_gate_pass_rate=None,
           first_merge_known=0, first_merge_rate=None, merged_steps=0)
    expect(rows[("local", "m-l")], "local", launches=1, first_launches=1, first_gate_pass_rate=0.0,
           first_merge_rate=0.0, merged_steps=0)
    expect(rows[("codex", "m2")], "fallback", launches=1, first_launches=0, first_gate_pass_rate=None,
           first_merge_rate=None, merged_steps=1)
    check(len(rows) == 4 and len(totals) == 1, f"an operator record made a route row: {sorted(rows)}")
    expect(totals[0], "totals", launches=9, tracked_launches=8, legacy_launches=1, incomplete_outcomes=1,
           unconfirmed_outcomes=1, unknown_outcomes=3, first_launches=6, first_gate_observed=5,
           first_gate_passes=4, first_gate_pass_rate=0.8, first_merge_known=3, first_merges=1,
           first_merge_rate=0.333, merged_steps=4, launches_per_merged_step=2.0, operator_merges=1,
           operator_waits=2, unavailable_routes=1, setup_failures=1)

    _, by_plan = report(one, two, by="plan")
    expect(by_plan[0], "plan-a", plan="plan-a", merged_steps=3, tracked_launches=7, launches_per_merged_step=2.33)
    expect(by_plan[1], "plan-b", plan="plan-b", merged_steps=1, first_merge_rate=1.0, launches_per_merged_step=1.0)

    for form in ("md", "tsv"):
        runs, ev, tot = tables(form, one, two)
        check([r[:2] for r in runs[1:]] == [["claude", "m1"], ["codex", "m2"], ["local", "m-l"]],
              f"{form} run table wrong: {runs}")
        cells = {(r[0], r[1]): dict(zip(ev[0], r)) for r in ev[1:]}
        expect(cells[("claude", "m1")], form + " claude", launches="6", unknown_outcomes="2", first_gate_passes="4",
               first_gate_observed="4", first_gate_pass_rate="100%", first_merges="1", first_merge_known="2",
               first_merge_rate="50%", merged_steps="3")
        expect(cells[("claude", "-")], form + " interrupted", first_gate_pass_rate="n/a", first_merge_rate="n/a")
        check(dict(zip(tot[0], tot[1])) == {k: str(v) for k, v in {
            "launches": 9, "tracked_launches": 8, "legacy_launches": 1, "incomplete_outcomes": 1,
            "unconfirmed_outcomes": 1, "unknown_outcomes": 3, "first_launches": 6, "first_gate_passes": 4,
            "first_gate_observed": 5, "first_gate_pass_rate": "80%", "first_merges": 1, "first_merge_known": 3,
            "first_merge_rate": "33%", "merged_steps": 4, "launches_per_merged_step": 2.0, "operator_merges": 1,
            "operator_waits": 2, "unavailable_routes": 1, "setup_failures": 1}.items()},
            f"{form} totals wrong: {tot}")
        check(str(d) not in str((runs, ev, tot)), "output shows a path")

    # the gate rate is 100% and the first-attempt merge rate is zero
    one.write_text("\n".join(launch("g1", "01-a", "claude", "failed", stage="scope")) + "\n")
    rows, totals = report(one)
    expect(rows[("claude", "m1")], "scope rejection", first_pass_rate=1.0, first_gate_pass_rate=1.0,
           first_merge_rate=0.0, merged_steps=0)
    expect(totals[0], "no merge", launches_per_merged_step=None)

    # an old ledger: no merge result is inferred. Attempt number 1 repeats; each gate line keeps its own launch.
    one.write_text("\n".join([
        run_line("01-a", "claude", 1), gate_line("01-a", "claude", 1, "fail"),
        run_line("01-a", "claude", 1), gate_line("01-a", "claude", 1, "pass"),
        run_line("02-b", "local", 1, model="m-l"),  # stopped before its gate line
        run_line("02-b", "codex", 1, model="m2"), gate_line("02-b", "codex", 1, "pass"),
    ]) + "\n")
    rows, totals = report(one)
    expect(rows[("claude", "m1")], "repeated legacy attempt", first_attempts_with_gate=2, first_pass_rate=0.5,
           first_gate_observed=1, first_gate_pass_rate=0.0, first_merge_rate=None)
    expect(rows[("local", "m-l")], "legacy without a gate", first_pass_rate=None, first_gate_observed=0)
    expect(totals[0], "old ledger", launches=4, tracked_launches=0, legacy_launches=4, unknown_outcomes=4,
           first_merge_known=0, first_merge_rate=None, merged_steps=0, launches_per_merged_step=None)

    # a new verified merge, with the records of usage.py
    one.write_text("")
    common = ("--step", "01-a", "--route", "claude", "--attempt", "1")
    aid = record(one, "--record", "start", *common)
    with one.open("a") as f:
        f.write(run_line("01-a", "claude", 1, attempt_id=aid) + "\n")
    record(one, "--record-gate", "pass", *common, "--attempt-id", aid)
    record(one, "--record", "outcome", *common, "--attempt-id", aid, "--stage", "merge", "--disposition", "merged",
           "--gate", "pass", "--merged-head", "0123456789ab")
    expect(report(one)[1][0], "verified merge", launches=1, unknown_outcomes=0, first_gate_pass_rate=1.0,
           first_merge_rate=1.0, merged_steps=1, launches_per_merged_step=1.0)

    # zero denominators
    one.write_text("")
    rows, totals = report(one)
    check(not rows, "an empty ledger has no route rows")
    expect(totals[0], "empty", launches=0, first_gate_pass_rate=None, first_merge_rate=None,
           launches_per_merged_step=None)
    expect(dict(zip(*tables("tsv", one)[2])), "empty tsv", first_merge_rate="n/a", launches_per_merged_step="n/a")


# ---- early stops: escalated steps by reason, and the attempts by number with their merges ----
def early(one, *lines):
    one.write_text("\n".join(lines) + "\n")
    r = run("--ledger", str(one), "--format", "json")
    check(r.returncode == 0, "report failed: " + r.stderr)
    return json.loads(r.stdout)


with tempfile.TemporaryDirectory() as d:
    one = pathlib.Path(d) / "plan-a" / "ledger.jsonl"
    one.parent.mkdir()
    data = early(
        one,
        # 01-a: a stop, then a merge after the orchestrator reopened the step. It still counts one time.
        rec("start", "a1", "01-a", "claude"),
        rec("outcome", "a1", "01-a", "claude", disposition="escalated", reason="worker-blocked", stage="gate",
            gate="fail"),
        *launch("a2", "01-a", "claude", "merged", attempt=2),
        # 02-b: stopped for another reason. 03-c: a stop record has no reason. 04-d: a plain failure.
        rec("outcome", "b1", "02-b", "claude", disposition="escalated", reason="no-progress", stage="gate", gate="fail"),
        rec("outcome", "c1", "03-c", "claude", disposition="escalated", stage="gate", gate="fail"),
        *launch("d1", "04-d", "claude", "failed", gate="fail", stage="gate"),
        *launch("d2", "04-d", "claude", "merged", attempt=2),
        *launch("d3", "04-d", "claude", "merged", attempt=3),
    )
    check(data["escalated"] == [{"reason": "no-progress", "steps": 1}, {"reason": "unknown", "steps": 1},
                                {"reason": "worker-blocked", "steps": 1}],
          f"escalated by reason wrong: {data['escalated']}")
    check(data["attempts_by_number"] == [{"attempt": 1, "launches": 4, "merges": 0},
                                         {"attempt": 2, "launches": 2, "merges": 2},
                                         {"attempt": 3, "launches": 1, "merges": 1}],
          f"attempts by number wrong: {data['attempts_by_number']}")
    for r in data["rows"]:
        check(r["unconfirmed_outcomes"] == 0, "an escalated outcome is a known outcome")
    # the md and tsv formats print the two tables after the totals
    for form in ("md", "tsv"):
        r = run("--ledger", str(one), "--format", form)
        blocks = r.stdout.strip().split("\n\n")
        check(len(blocks) == 5, f"{form}: expected five tables, got {len(blocks)}")
        check("worker-blocked" in blocks[3] and "attempt" in blocks[4], f"{form}: early-stop tables wrong")

    # the reason of a stop is a word. The record has the reason and no path.
    record(one, "--record", "outcome", "--step", "05-e", "--route", "claude", "--attempt", "1", "--stage", "gate",
           "--disposition", "escalated", "--reason", "no-progress")
    rec_line = json.loads(one.read_text().splitlines()[-1])
    check(rec_line["disposition"] == "escalated" and rec_line["reason"] == "no-progress", f"record wrong: {rec_line}")
    # a record without a reason has no key
    record(one, "--record", "outcome", "--step", "06-f", "--route", "claude", "--attempt", "1",
           "--disposition", "failed")
    check("reason" not in json.loads(one.read_text().splitlines()[-1]), "a record without a reason must have no key")

    # an old ledger without the new field: no escalated step, the attempts are still counted
    old = early(one, run_line("01-a", "claude", 1), gate_line("01-a", "claude", 1, "pass"),
                run_line("02-b", "claude", 1), gate_line("02-b", "claude", 1, "fail"),
                run_line("02-b", "claude", 2), gate_line("02-b", "claude", 2, "pass"))
    check(old["escalated"] == [], "an old ledger has no escalated step")
    check(old["attempts_by_number"] == [{"attempt": 1, "launches": 2, "merges": 0},
                                        {"attempt": 2, "launches": 1, "merges": 0}],
          f"old ledger attempts wrong: {old['attempts_by_number']}")

# ---- gate time: the gate line and the outcome line can have gate_ms; old lines stay valid ----
with tempfile.TemporaryDirectory() as d:
    one = pathlib.Path(d) / "plan-a" / "ledger.jsonl"
    one.parent.mkdir()
    record(one, "--record-gate", "pass", "--step", "01-a", "--route", "claude", "--attempt", "1", "--gate-ms", "1500")
    check(json.loads(one.read_text().splitlines()[-1])["gate_ms"] == 1500, "the gate line has no gate_ms")
    record(one, "--record-gate", "pass", "--step", "01-b", "--route", "claude", "--attempt", "1")
    check("gate_ms" not in json.loads(one.read_text().splitlines()[-1]), "a gate line without a time has no key")
    record(one, "--record", "outcome", "--step", "01-a", "--route", "claude", "--attempt", "1", "--gate", "pass",
           "--gate-ms", "1500", "--disposition", "merged", "--stage", "merge")
    check(json.loads(one.read_text().splitlines()[-1])["gate_ms"] == 1500, "the outcome line has no gate_ms")
    # a record with a gate time on both lines counts once; the median and the total are in seconds
    data = early(
        one,
        run_line("01-a", "claude", 1, attempt_id="a1"),
        json.dumps({"kind": "gate", "step": "01-a", "route": "claude", "attempt": 1, "gate": "pass", "gate_ms": 1500,
                    "attempt_id": "a1"}),
        json.dumps({"kind": "outcome", "step": "01-a", "route": "claude", "attempt": 1, "attempt_id": "a1",
                    "launched": True, "gate": "pass", "gate_ms": 1500, "disposition": "merged", "stage": "merge"}),
        run_line("02-b", "claude", 1, attempt_id="b1"),
        json.dumps({"kind": "outcome", "step": "02-b", "route": "claude", "attempt": 1, "attempt_id": "b1",
                    "launched": True, "gate": "fail", "gate_ms": 2500, "disposition": "failed", "stage": "gate"}),
        run_line("03-c", "claude", 1),   # an old line: no gate time
        gate_line("03-c", "claude", 1, "pass"),
    )
    row = data["rows"][0]
    check(row["gate_runs_timed"] == 2 and row["gate_seconds_total"] == 4.0 and row["gate_seconds_median"] == 2.0,
          f"gate time wrong: {row}")
    for form in ("md", "tsv"):
        r = run("--ledger", str(one), "--format", form)
        first = r.stdout.split("\n\n")[0]
        check("gate_seconds_total" in first and "gate_seconds_median" in first, f"{form}: no gate time column")
        check("4.0" in first and "2.0" in first, f"{form}: gate time not printed")
    # a ledger without any gate time prints n/a, not a number
    none = early(one, run_line("01-a", "claude", 1), gate_line("01-a", "claude", 1, "pass"))
    check(none["rows"][0]["gate_seconds_total"] is None and none["rows"][0]["gate_runs_timed"] == 0,
          f"old ledger must have no gate time: {none['rows'][0]}")
    r = run("--ledger", str(one), "--format", "tsv")
    check("n/a" in r.stdout.split("\n\n")[0].splitlines()[1], "an old ledger must print n/a for the gate time")

print("PASS")

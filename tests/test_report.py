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


# a legacy report must not change when the same ledger also has start and outcome records
with tempfile.TemporaryDirectory() as d:
    led = pathlib.Path(d) / "ledger.jsonl"
    legacy = [
        json.dumps({"step": "00-old", "agent": "claude", "seconds": 7, "cost_usd": 0.1}),
        run_line("01-a", "claude", 1), gate_line("01-a", "claude", 1, "pass"),
        run_line("02-b", "codex", 1, model="m2"), gate_line("02-b", "codex", 1, "fail"),
    ]
    led.write_text("\n".join(legacy) + "\n")
    before = [run("--ledger", str(led), "--format", f).stdout for f in ("json", "md", "tsv")]

    common = ("--step", "01-a", "--route", "claude", "--attempt", "1")
    first = record(led, "--record", "start", *common)
    record(led, "--record", "outcome", *common, "--attempt-id", first, "--stage", "scope",
           "--disposition", "failed", "--gate", "pass", "--gate-exit", "0", "--gate-timeout", "false",
           "--worker-exit", "0", "--worker-timeout", "false", "--elapsed", "3")
    second = record(led, "--record", "start", *common)  # the same attempt number after a reset
    check(first and second and first != second, "attempt identity is not unique")
    record(led, "--record", "outcome", "--step", "03-op", "--route", "operator", "--attempt", "1",
           "--launched", "false", "--stage", "operator", "--disposition", "wait")
    after = [run("--ledger", str(led), "--format", f).stdout for f in ("json", "md", "tsv")]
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

print("PASS")

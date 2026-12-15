#!/usr/bin/env python3
"""Run me when: you write or read evidence records, or ask if the evidence of a plan head is fresh.

Evidence records and the freshness verdict (design: plans/archive/test-scheduling/design.md).

  evidence.py tree WORKTREE
  evidence.py record WORK [--json FILE]        (record JSON on stdin without --json)
  evidence.py verdict WORK --tree T --level L --command-digest D --declaration-digest D
  evidence.py status REPO PLAN WORK            (read-only, for acceptance of the plan head)

Python standard library only. Exit codes: 0 ok (verdict: fresh), 1 verdict stale or missing, 2 bad input."""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

try:
    import fcntl
except ImportError:  # Windows: a single O_APPEND write is the fallback
    fcntl = None

SCHEMA = 1
LEDGER = "evidence.jsonl"
LEVELS = ("focused", "regression", "full")
RESULTS = ("pass", "fail", "timeout", "error")
FORBIDDEN_KEYS = {"log", "logs", "prompt", "stdout", "stderr", "output", "text"}
REQUIRED = ("tree", "level", "result", "command_digest")
ABS_PATH = re.compile(r"^(/|[A-Za-z]:[\\/]|\\\\|~)")


class Bad(Exception):
    pass


def git(cwd, *args, env=None) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=env)
    if proc.returncode != 0:
        raise Bad(f"git {' '.join(args)}: {proc.stderr.strip() or 'failed'}")
    return proc.stdout.strip()


def tree_of(worktree) -> str:
    """Tree of all tracked and untracked files that Git does not ignore. Uses a temporary index."""
    worktree = str(worktree)
    with tempfile.TemporaryDirectory(prefix="evidence-index-") as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=os.path.join(tmp, "index"))
        top = git(worktree, "rev-parse", "--show-toplevel")
        has_head = subprocess.run(["git", "rev-parse", "--verify", "-q", "HEAD"], cwd=top,
                                  capture_output=True).returncode == 0
        if has_head:
            git(top, "read-tree", "HEAD", env=env)
        git(top, "add", "-A", "--", ".", env=env)
        return git(top, "write-tree", env=env)


def check_strings(value, where="record") -> None:
    if isinstance(value, dict):
        for k, v in value.items():
            if k in FORBIDDEN_KEYS:
                raise Bad(f"{where}: key '{k}' is not allowed (no log text or prompt)")
            check_strings(v, f"{where}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            check_strings(v, f"{where}[{i}]")
    elif isinstance(value, str):
        if ABS_PATH.match(value) or ".." in re.split(r"[\\/]", value):
            raise Bad(f"{where}: a path outside the repository is not allowed")


def validate(rec) -> None:
    if not isinstance(rec, dict):
        raise Bad("record must be a JSON object")
    for key in REQUIRED:
        if not isinstance(rec.get(key), str) or not rec[key]:
            raise Bad(f"record needs a non-empty '{key}'")
    if rec["level"] not in LEVELS:
        raise Bad(f"unknown level '{rec['level']}'")
    if rec["result"] not in RESULTS:
        raise Bad(f"unknown result '{rec['result']}'")
    check_strings(rec)


def append_line(ledger: Path, rec: dict) -> None:
    """Append one record under a lock. Start a new line first if a writer left a partial line."""
    line = json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n"
    fd = os.open(ledger, os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        if fcntl:
            fcntl.flock(fd, fcntl.LOCK_EX)
        size = os.fstat(fd).st_size
        prefix = b""
        if size:
            if os.pread(fd, 1, size - 1) != b"\n":
                prefix = b"\n"
        os.write(fd, prefix + line.encode("utf-8"))
    finally:
        os.close(fd)  # closing releases the lock


def write_record(work, rec: dict) -> dict:
    validate(rec)
    rec = dict(rec)
    rec["schema"] = SCHEMA
    rec.setdefault("ts", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    append_line(work / LEDGER, rec)
    return rec


def read_records(work) -> tuple[list[dict], int]:
    """Return (records of the current schema, count of lines that were ignored)."""
    path = Path(work) / LEDGER
    records, ignored = [], 0
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return records, ignored
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            ignored += 1
            continue
        if not isinstance(rec, dict) or rec.get("schema") != SCHEMA:
            ignored += 1  # partial line, older schema or newer schema
            continue
        records.append(rec)
    return records, ignored


def skipped_count(rec):
    ids = rec.get("ids")
    if isinstance(ids, dict) and isinstance(ids.get("skipped"), int):
        return ids["skipped"]
    return None


def first_reason(rec, i, records, want) -> str | None:
    """The first of the six conditions that fails for this record, or None."""
    if rec.get("tree") != want["tree"]:
        return "tree changed"
    if rec.get("level") != want["level"]:
        return f"level differs (record {rec.get('level')}, needed {want['level']})"
    if rec.get("command_digest") != want["command_digest"]:
        return "command changed"
    if rec.get("declaration_digest") != want["declaration_digest"]:
        return "declaration changed"
    if rec.get("result") != "pass":
        return f"result is {rec.get('result')}"
    if rec.get("exact") is not True:
        return "record is not exact"
    for c in rec.get("commands") or []:
        if isinstance(c, dict) and c.get("timeout"):
            return "a command timed out"
    skipped = skipped_count(rec)
    if skipped:
        for earlier in records[:i]:
            before = skipped_count(earlier)
            if (before is not None and skipped > before and earlier.get("level") == rec["level"]
                    and earlier.get("result") == "pass"):
                return "a test that an earlier record ran is skipped"
    if owed_contracts(records, want["tree"]):
        return "a contract check is owed"
    return None


def owed_contracts(records, tree) -> list[str]:
    """Contract checks owed for the tree and not discharged. Keys are 'name@consumer'."""
    owed, done = {}, set()
    for r in records:
        if r.get("tree") != tree or not r.get("contract"):
            continue
        key = f"{r['contract']}@{r.get('consumer', '')}"
        if r.get("kind") == "owed":
            owed[key] = True
        elif r.get("kind") == "discharged" and r.get("result") == "pass":
            done.add(key)
    return sorted(k for k in owed if k not in done)


def verdict(work, want: dict) -> tuple[str, str, dict | None]:
    """Return (verdict, first reason, fresh record or None)."""
    records, _ = read_records(work)
    checks = [r for r in records if r.get("kind") not in ("owed", "discharged")]
    if not checks:
        return "missing", "no evidence record", None
    best = None  # (progress, index, reason)
    order = ("tree changed", "level differs", "command changed", "declaration changed")
    for i, rec in enumerate(records):
        if rec.get("kind") in ("owed", "discharged"):
            continue
        reason = first_reason(rec, i, records, want)
        if reason is None:
            return "fresh", "all conditions hold", rec
        progress = next((n for n, p in enumerate(order) if reason.startswith(p)), len(order))
        if best is None or (progress, i) >= (best[0], best[1]):
            best = (progress, i, reason)
    return "stale", best[2], None


def commits_since(repo, rec) -> list[str]:
    commit = rec.get("commit")
    if not isinstance(commit, str) or not commit:
        return []
    try:
        return git(repo, "log", "--oneline", f"{commit}..HEAD").splitlines()
    except Bad:
        return []


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def status(repo, plan, work) -> tuple[int, list[str]]:
    """Read-only report for the plan head: verdict for acceptance (full level)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import levels  # noqa: E402

    out = [f"plan {plan}"]
    head = git(repo, "rev-parse", "HEAD")
    tree = git(repo, "rev-parse", "HEAD^{tree}")
    out.append(f"head {head[:12]} tree {tree[:12]}")
    try:
        raw = subprocess.run(["git", "show", "HEAD:test-levels.toml"], cwd=repo,
                             capture_output=True, check=True).stdout
    except (subprocess.CalledProcessError, OSError):
        out.append("verdict missing: no test-levels.toml at the plan head. The plan head is NOT ACCEPTED.")
        return 1, out
    with tempfile.TemporaryDirectory(prefix="evidence-decl-") as tmp:
        decl = Path(tmp) / "test-levels.toml"
        decl.write_bytes(raw)
        try:
            data = levels.load(decl)
        except Exception as exc:  # noqa: BLE001 - report any parse problem
            raise Bad(f"declaration does not parse: {exc}")
    want = {"tree": tree, "level": "full",
            "command_digest": levels.commands_digest(data["levels"]["full"]),
            "declaration_digest": hashlib.sha256(raw).hexdigest()}
    v, reason, rec = verdict(work, want)
    out.append(f"verdict {v}: {reason}")
    records, ignored = read_records(work)
    if ignored:
        out.append(f"ignored {ignored} unreadable or older record line(s)")
    owed = owed_contracts(records, tree)
    if owed:
        out.append("owed contract checks: " + ", ".join(owed))
    last = rec
    if last is None:
        passes = [r for r in records if r.get("result") == "pass" and r.get("level") == "full"
                  and r.get("kind") not in ("owed", "discharged")]
        last = passes[-1] if passes else None
    if last is None:
        out.append("last fresh record: none")
    else:
        since = commits_since(repo, last)
        label = "last fresh record" if rec else "last passing full record (not fresh)"
        out.append(f"{label}: tree {str(last.get('tree'))[:12]} at {last.get('ts', '?')}")
        out.append(f"commits since it: {len(since)}")
        out.extend(f"  {s}" for s in since)
    return (0 if v == "fresh" else 1), out


def parse_flags(args, names):
    vals, rest, i = {}, [], 0
    while i < len(args):
        a = args[i]
        if a.startswith("--") and a[2:] in names:
            if i + 1 >= len(args):
                raise Bad(f"{a} needs a value")
            vals[a[2:]] = args[i + 1]
            i += 2
        else:
            rest.append(a)
            i += 1
    return vals, rest


def main(argv) -> int:
    try:
        if len(argv) < 2:
            raise Bad("usage: evidence.py tree|record|verdict|status ...")
        cmd, args = argv[1], argv[2:]
        if cmd == "tree":
            if len(args) != 1:
                raise Bad("usage: evidence.py tree WORKTREE")
            print(tree_of(args[0]))
            return 0
        if cmd == "record":
            flags, rest = parse_flags(args, {"json"})
            if len(rest) != 1:
                raise Bad("usage: evidence.py record WORK [--json FILE]")
            raw = Path(flags["json"]).read_text(encoding="utf-8") if "json" in flags else sys.stdin.read()
            try:
                rec = json.loads(raw)
            except ValueError as exc:
                raise Bad(f"record is not JSON: {exc}")
            write_record(rest[0], rec)
            return 0
        if cmd == "verdict":
            flags, rest = parse_flags(args, {"tree", "level", "command-digest", "declaration-digest"})
            need = ("tree", "level", "command-digest", "declaration-digest")
            if len(rest) != 1 or any(n not in flags for n in need):
                raise Bad("usage: evidence.py verdict WORK --tree T --level L "
                          "--command-digest D --declaration-digest D")
            want = {k.replace("-", "_"): flags[k] for k in need}
            v, reason, _ = verdict(rest[0], want)
            print(f"{v}: {reason}")
            return 0 if v == "fresh" else 1
        if cmd == "status":
            if len(args) != 3:
                raise Bad("usage: evidence.py status REPO PLAN WORK")
            code, lines = status(*args)
            print("\n".join(lines))
            return code
        raise Bad(f"unknown command '{cmd}'")
    except Bad as exc:
        print(f"evidence: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))

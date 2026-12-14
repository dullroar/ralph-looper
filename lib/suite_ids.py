#!/usr/bin/env python3
"""Run me when: I need the test IDs of a run, or must prove that two runs have the same tests.

Reads test IDs from three report formats and compares two ID lists exactly.
Uses only the standard library.

  suite_ids.py collect unittest-verbose LOG [--out FILE]
  suite_ids.py collect junit GLOB [--out FILE]
  suite_ids.py collect lines FILE [--out FILE]
  suite_ids.py compare BEFORE AFTER [--retired FILE]

The list has one `status<TAB>id` line for each test occurrence, sorted.
The statuses are pass, fail, error and skip. An ID that occurs more than one time
is a duplicate. Each occurrence stays in the list.

Exit codes: 0 equal or only new IDs, 1 a difference that fails, 2 a report that
cannot be read or has no test."""
import argparse
import glob
import hashlib
import re
import sys
import xml.etree.ElementTree as ET

STATUSES = ("pass", "fail", "error", "skip")


class ReportError(Exception):
    """A report cannot be read or has no test."""


def clean_id(text: str) -> str:
    return " ".join(text.split())


# ---- unittest verbose ------------------------------------------------------

_HEAD = re.compile(r"^(?P<name>\w+) \((?P<path>[\w.]+)\)(?P<extra>.*?)$")
_RESULT = re.compile(r"^(?P<head>.*?) \.\.\. ?(?P<status>.*)$")
_SUB = re.compile(r"^\s+(?P<name>\w+) \((?P<path>[\w.]+)\)(?P<extra>.*?) \.\.\. ?(?P<status>.*)$")


def _status_of(word: str):
    word = word.strip()
    if word == "ok" or word.startswith("expected failure"):
        return "pass"
    if word == "FAIL" or word.startswith("unexpected success"):
        return "fail"
    if word == "ERROR":
        return "error"
    if word.startswith("skipped"):
        return "skip"
    return None


def _test_id(name: str, path: str) -> str:
    # Python 3.12 prints `name (pkg.Class.name)`. Older versions print `name (pkg.Class)`.
    return path if path.endswith("." + name) else path + "." + name


def parse_unittest_verbose(text: str):
    rows = []
    pending = None  # (id, saw_subtest) of a test line without a status
    header = None  # a docstring test: the second line carries the status

    def flush_pending():
        nonlocal pending
        if pending is not None and not pending[1]:
            rows.append(("error", pending[0]))  # no status and no subtest: unfinished
        pending = None

    for line in text.splitlines():
        sub = _SUB.match(line)
        if sub and pending is not None:
            status = _status_of(sub.group("status"))
            if status:
                tid = _test_id(sub.group("name"), sub.group("path"))
                extra = clean_id(sub.group("extra"))
                rows.append((status, clean_id(tid + (" " + extra if extra else ""))))
                pending = (pending[0], True)
            continue
        if line.startswith(" "):
            continue
        if header is not None:
            res = _RESULT.match(line)
            if res and _status_of(res.group("status")):
                rows.append((_status_of(res.group("status")), header))
                header = None
                continue
            header = None
        res = _RESULT.match(line)
        if res:
            head = _HEAD.match(res.group("head"))
            if head and not head.group("extra").strip():
                flush_pending()
                tid = _test_id(head.group("name"), head.group("path"))
                status = _status_of(res.group("status"))
                if status:
                    rows.append((status, tid))
                elif res.group("status").strip() == "":
                    pending = (tid, False)
                continue
        head = _HEAD.match(line)
        if head and not head.group("extra").strip() and " ... " not in line:
            flush_pending()
            header = _test_id(head.group("name"), head.group("path"))
    flush_pending()
    return rows


# ---- JUnit XML -------------------------------------------------------------

def parse_junit_file(path: str):
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError as exc:
        raise ReportError(f"cannot read {path}: {exc.strerror}") from exc
    lowered = data.lower()
    if b"<!doctype" in lowered or b"<!entity" in lowered:
        raise ReportError(f"{path}: DOCTYPE and ENTITY are not allowed")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise ReportError(f"{path}: not valid XML: {exc}") from exc
    rows = []
    for case in root.iter("testcase"):
        name = case.get("name")
        if not name:
            raise ReportError(f"{path}: a testcase has no name")
        classname = case.get("classname")
        tid = clean_id(f"{classname}.{name}" if classname else name)
        tags = {child.tag for child in case}
        if "error" in tags:
            status = "error"
        elif "failure" in tags:
            status = "fail"
        elif "skipped" in tags:
            status = "skip"
        else:
            status = "pass"
        rows.append((status, tid))
    return rows


def parse_junit(pattern: str):
    files = sorted(glob.glob(pattern))
    if not files:
        raise ReportError(f"no file matches {pattern}")
    rows = []
    for path in files:
        rows.extend(parse_junit_file(path))
    return rows


# ---- lines -----------------------------------------------------------------

def parse_lines(text: str, where: str):
    rows = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) != 2 or parts[0] not in STATUSES or not parts[1].strip():
            raise ReportError(f"{where}:{number}: expected status<TAB>id with a status of {', '.join(STATUSES)}")
        rows.append((parts[0], parts[1].strip()))
    return rows


def read_text(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise ReportError(f"cannot read {path}: {exc}") from exc


def read_list(path: str):
    rows = parse_lines(read_text(path), path)
    if not rows:
        raise ReportError(f"{path}: no test")
    return rows


# ---- collect ---------------------------------------------------------------

def render(rows) -> str:
    return "".join(f"{status}\t{tid}\n" for status, tid in sorted(rows, key=lambda r: (r[1], r[0])))


def cmd_collect(args) -> int:
    if args.format == "unittest-verbose":
        rows = parse_unittest_verbose(read_text(args.source))
    elif args.format == "junit":
        rows = parse_junit(args.source)
    else:
        rows = parse_lines(read_text(args.source), args.source)
    if not rows:
        raise ReportError(f"{args.source}: no test")
    text = render(rows)
    if args.out:
        try:
            with open(args.out, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
        except OSError as exc:
            raise ReportError(f"cannot write {args.out}: {exc.strerror}") from exc
    counts = {s: sum(1 for r in rows if r[0] == s) for s in STATUSES}
    seen = {}
    for _, tid in rows:
        seen[tid] = seen.get(tid, 0) + 1
    duplicates = sum(1 for n in seen.values() if n > 1)
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    print(f"total={len(rows)} pass={counts['pass']} fail={counts['fail']} error={counts['error']} "
          f"skip={counts['skip']} duplicates={duplicates} sha256={digest}")
    return 0


# ---- compare ---------------------------------------------------------------

def read_retired(path: str):
    retired = {}
    for number, line in enumerate(read_text(path).splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        if parts[0] == "id" and number == 1:
            continue
        if len(parts) != 3 or not all(p.strip() for p in parts):
            raise ReportError(f"{path}:{number}: expected id<TAB>owner_id<TAB>reason")
        retired[parts[0].strip()] = parts[1].strip()
    return retired


def index(rows):
    table = {}
    for status, tid in rows:
        table.setdefault(tid, []).append(status)
    return table


def cmd_compare(args) -> int:
    before = index(read_list(args.before))
    after = index(read_list(args.after))
    retired = read_retired(args.retired) if args.retired else {}
    problems = []
    for tid in sorted(before):
        if tid in after:
            continue
        owner = retired.get(tid)
        if owner is None:
            problems.append(f"MISSING {tid}")
        elif owner not in after:
            problems.append(f"MISSING {tid} (retired, but owner {owner} is not in AFTER)")
    for tid in sorted(after):
        if len(after[tid]) > 1 and len(after[tid]) > max(1, len(before.get(tid, []))):
            problems.append(f"DUPLICATE {tid} ({len(after[tid])} times, {len(before.get(tid, []))} before)")
        if tid in before and "pass" in before[tid] and "skip" in after[tid] and "pass" not in after[tid]:
            problems.append(f"SKIPPED {tid} (passed before)")
    for tid in sorted(set(after) - set(before)):
        print(f"NEW {tid}")
    for line in problems:
        print(line)
    if problems:
        return 1
    print(f"equal: {len(before)} IDs before, {len(after)} IDs after")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    col = sub.add_parser("collect")
    col.add_argument("format", choices=("unittest-verbose", "junit", "lines"))
    col.add_argument("source")
    col.add_argument("--out")
    cmp_ = sub.add_parser("compare")
    cmp_.add_argument("before")
    cmp_.add_argument("after")
    cmp_.add_argument("--retired")
    args = parser.parse_args(argv)
    try:
        return cmd_collect(args) if args.command == "collect" else cmd_compare(args)
    except ReportError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

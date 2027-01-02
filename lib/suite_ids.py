#!/usr/bin/env python3
"""Run me when: I need the test IDs of a run, or must prove that two runs have the same tests.

Reads test IDs from three report formats and compares two ID lists exactly.
Uses only the standard library.

  suite_ids.py collect unittest-verbose LOG [--out FILE] [--command-ends N,N,...]
  suite_ids.py collect pytest-verbose LOG [--out FILE]
  suite_ids.py collect junit GLOB [--out FILE]
  suite_ids.py collect lines FILE [--out FILE]
  suite_ids.py compare BEFORE AFTER [--retired FILE]

The list has one `status<TAB>id` line for each test occurrence, sorted.
The statuses are pass, fail, error and skip. An ID that occurs more than one time
is a duplicate. Each occurrence stays in the list.

`collect unittest-verbose` also checks the rows against the summary that unittest
prints at the end (`Ran N tests`, then `OK` or `FAILED (failures=F, errors=E, ...)`).
A test with subtests is one test, as unittest counts it. Each subtest result counts in
its own status. The report must have exactly one summary. If a count differs, it prints
one line `inventory does not match the suite summary: ...`, writes no list and exits 2.

`collect pytest-verbose` reads the result lines of `pytest -v` (`<nodeid> PASSED [ 50%]`) and checks them
against the one final summary line (`3 failed, 10 passed, 1 xfailed in 1.2s`). XFAIL is a skip.
A setup or teardown error is a row of its own, as pytest counts it. The same mismatch message and exit code apply.
The output of `-q` has no result lines, so it has no test.

Exit codes: 0 equal or only new IDs, 1 a difference that fails, 2 a report that
cannot be read, has no test or does not match its summary."""
import argparse
import glob
import hashlib
import os
import re
import sys
import xml.etree.ElementTree as ET

STATUSES = ("pass", "fail", "error", "skip")


class ReportError(Exception):
    """A report cannot be read or has no test."""


class SummaryError(ReportError):
    """The inventory of a verbose unittest report does not match its summary."""


def clean_id(text: str) -> str:
    return " ".join(text.split())


# ---- unittest verbose ------------------------------------------------------

# A test class made in a function has `<locals>` in its path: `make.<locals>.Gen.test_x`.
_PATH = r"(?:[\w.]|<locals>)+"
_HEAD = re.compile(r"^(?P<name>\w+) \((?P<path>" + _PATH + r")\)(?P<extra>.*?)$")
_RESULT = re.compile(r"^(?P<head>.*?) \.\.\. ?(?P<status>.*)$")
_SUB = re.compile(r"^\s+(?P<name>\w+) \((?P<path>" + _PATH + r")\)(?P<extra>.*?) \.\.\. ?(?P<status>.*)$")

# Fixture records. unittest (3.11 and 3.12, suite.py `_createClassOrModuleLevelException`) reports
# a SkipTest or an error in a class or module fixture as a record of its own: `addSkip` or
# `addError` on an `_ErrorHolder`, printed as `setUpClass (pkg.Class) ... skipped '...'`.
# The runner counts it in `skipped` or `errors` (runner.py, `result.skipped`, `result.errors`),
# but `testsRun` grows only in `startTest`, so `Ran N` does not include it.
# So: a fixture record is a row and a status count, and it is not a test.
_FIXTURES = frozenset(("setUpClass", "tearDownClass", "setUpModule", "tearDownModule"))


def _kind_of(word: str):
    """The unittest summary count that a result word belongs to, or None for `ok`."""
    word = word.strip()
    if word == "ok":
        return "pass"
    if word.startswith("expected failure"):
        return "expected failures"
    if word.startswith("unexpected success"):
        return "unexpected successes"
    if word == "FAIL":
        return "failures"
    if word == "ERROR":
        return "errors"
    if word.startswith("skipped"):
        return "skipped"
    return None


_STATUS_OF_KIND = {"pass": "pass", "expected failures": "pass", "unexpected successes": "fail",
                   "failures": "fail", "errors": "error", "skipped": "skip"}


def _status_of(word: str):
    kind = _kind_of(word)
    return _STATUS_OF_KIND[kind] if kind else None


def _test_id(name: str, path: str) -> str:
    # Python 3.12 prints `name (pkg.Class.name)`. Older versions print `name (pkg.Class)`.
    return path if path.endswith("." + name) else path + "." + name


# IsolatedAsyncioTestCase can write a slow-task diagnostic after the dots and
# before the runner writes its status. Never infer a status from a diagnostic.
_SLOW_TASK = re.compile(r"Executing <Task (?:pending|finished|cancelling|cancelled) name=.+ coro=<.+>.*> took \d+\.\d{3} seconds")


def _unittest_lines(text):
    prefix = None
    for line in text.splitlines():
        if prefix is not None:
            if _SLOW_TASK.fullmatch(line):
                continue
            if _kind_of(line):
                yield prefix + line
                prefix = None
                continue
            raise SummaryError(_MISMATCH + "incomplete async result")
        head, sep, status = line.partition(" ... ")
        if sep and _SLOW_TASK.fullmatch(status) and _HEAD.fullmatch(head):
            prefix = head + sep
        else:
            yield line
    if prefix is not None:
        raise SummaryError(_MISMATCH + "incomplete async result")


def parse_unittest_verbose(text: str):
    rows = []
    pending = None  # (id, saw_subtest) of a test line without a status
    header = None  # a docstring test: the second line carries the status
    tests = 0  # tests as unittest counts them: a test with subtests is one test
    kinds = {}  # rows for each count of the unittest summary

    def add(kind, tid, is_test=True):
        nonlocal tests
        rows.append((_STATUS_OF_KIND[kind], tid))
        kinds[kind] = kinds.get(kind, 0) + 1
        tests += is_test

    def flush_pending():
        nonlocal pending
        if pending is not None and not pending[1]:
            add("errors", pending[0], is_test=False)  # no status and no subtest: unfinished
        pending = None

    for line in _unittest_lines(text):
        sub = _SUB.match(line)
        if sub and pending is not None:
            kind = _kind_of(sub.group("status"))
            if kind:
                tid = _test_id(sub.group("name"), sub.group("path"))
                extra = clean_id(sub.group("extra"))
                add(kind, clean_id(tid + (" " + extra if extra else "")), is_test=False)
                pending = (pending[0], True)
            continue
        if line.startswith(" "):
            continue
        if header is not None:
            res = _RESULT.match(line)
            if res and _kind_of(res.group("status")):
                add(_kind_of(res.group("status")), header)
                header = None
                continue
            header = None
        res = _RESULT.match(line)
        if res:
            head = _HEAD.match(res.group("head"))
            if head and not head.group("extra").strip():
                flush_pending()
                tid = _test_id(head.group("name"), head.group("path"))
                kind = _kind_of(res.group("status"))
                if kind:
                    add(kind, tid, is_test=not (head.group("name") in _FIXTURES and kind != "pass"))
                elif res.group("status").strip() == "":
                    pending = (tid, False)
                    tests += 1
                continue
        head = _HEAD.match(line)
        if head and not head.group("extra").strip() and " ... " not in line:
            flush_pending()
            header = _test_id(head.group("name"), head.group("path"))
    flush_pending()
    return rows, tests, kinds


# The summary that unittest prints at the end of a run.
_RAN = re.compile(r"^Ran (\d+) tests? in ")
_VERDICT = re.compile(r"^(OK|FAILED)(?: \((.*)\))?$")
_SUMMARY_KEYS = ("failures", "errors", "skipped", "expected failures", "unexpected successes")
_MISMATCH = "inventory does not match the suite summary: "


def read_summary(text: str):
    """Return (tests, counts) from the summary, or raise ReportError if it is not exactly one."""
    lines = text.splitlines()
    ran = [i for i, line in enumerate(lines) if _RAN.match(line)]
    if len(ran) != 1:
        found = "no" if not ran else str(len(ran))
        raise SummaryError(f"{_MISMATCH}{found} `Ran N tests` line, expected exactly one")
    index = ran[0] + 1
    while index < len(lines) and not lines[index].strip():
        index += 1
    verdict = _VERDICT.match(lines[index]) if index < len(lines) else None
    if not verdict:
        raise SummaryError(f"{_MISMATCH}no OK or FAILED line after `Ran N tests`")
    counts = dict.fromkeys(_SUMMARY_KEYS, 0)
    for part in (verdict.group(2) or "").split(","):
        part = part.strip()
        if not part:
            continue
        key, _, number = part.rpartition("=")
        if key not in counts or not number.isdigit():
            raise SummaryError(f"{_MISMATCH}cannot read `{part}`")
        counts[key] = int(number)
    return int(_RAN.match(lines[ran[0]]).group(1)), counts


def check_summary(text: str, tests: int, kinds) -> None:
    """Fail unless the parsed inventory has the tests and counts of the unittest summary.

    A test with subtests is one test, as unittest counts it. A subtest result counts
    in its own status, as unittest counts it. An unfinished test counts as an error."""
    ran, counts = read_summary(text)
    differ = []
    if tests != ran:
        differ.append(f"tests parsed {tests}, summary {ran}")
    for key in _SUMMARY_KEYS:
        if kinds.get(key, 0) != counts[key]:
            differ.append(f"{key} parsed {kinds.get(key, 0)}, summary {counts[key]}")
    if differ:
        raise SummaryError(_MISMATCH + "; ".join(differ))


def command_reports(path, ends):
    """Read complete command outputs by byte offset, including the command in the first line."""
    try:
        start = 0
        with open(path, "rb") as log:
            size = os.fstat(log.fileno()).st_size
            for value in ends.split(","):
                end = int(value)
                if not start < end <= size:
                    raise ReportError("invalid command boundaries")
                block = log.read(end - start)
                if len(block) != end - start or not block.startswith(b"$ "):
                    raise ReportError("invalid command boundaries")
                yield block.decode("utf-8")
                start = end
            if start != size or log.read(1):
                raise ReportError("incomplete command boundaries")
    except (OSError, ValueError, OverflowError) as exc:
        raise ReportError(f"cannot read command output: {exc}") from exc


def unittest_inventory(path, ends):
    reports = command_reports(path, ends) if ends else [read_text(path)]
    combined = []
    for text in reports:
        rows, tests, kinds = parse_unittest_verbose(text)
        if rows:
            check_summary(text, tests, kinds)
            combined.extend(rows)
        elif ends and (re.search(r"-m\s+unittest\b", text.partition("\n")[0])
                       or any(_RAN.match(line) or _HEAD.match(line) for line in text.splitlines())):
            raise SummaryError(_MISMATCH + "unittest command has no readable tests")
    return combined


# ---- pytest verbose --------------------------------------------------------

# `pytest -v` prints `<nodeid> STATUS [ NN%]`. With pytest-xdist it prints `[gw0] [ NN%] STATUS <nodeid>`.
# A skip reason may follow the status in parentheses.
_PY_WORDS = "PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS"
_PY_ROW = re.compile(r"^(?P<id>\S+::\S.*?) (?P<word>" + _PY_WORDS + r")(?: \(.*\))?(?:\s+\[\s*\d+%\])?\s*$")
_PY_XDIST = re.compile(r"^\[gw\d+\] \[\s*\d+%\] (?P<word>" + _PY_WORDS + r") (?P<id>\S+::\S.*?)\s*$")
_PY_SHORT = re.compile(r"^=+ short test summary info =+$")
_PY_PART = r"\d+ (?:failed|passed|skipped|xfailed|xpassed|errors?|warnings?|deselected|rerun|subtests? \w+)"
_PY_FINAL = re.compile(r"^=*\s*(?P<parts>(?:" + _PY_PART + r"(?:, )?)+) in [\d.]+s(?: \(\d+:\d{2}:\d{2}\))?\s*=*$")
_PY_KINDS = ("failed", "passed", "skipped", "xfailed", "xpassed", "error")
# The summary word of each status.
_PY_KIND_OF = {"PASSED": "passed", "FAILED": "failed", "ERROR": "error", "SKIPPED": "skipped",
               "XFAIL": "xfailed", "XPASS": "xpassed"}
# The row status. XFAIL is a skip. XPASS is a pass, unless the summary does not count it
# as `xpassed` (strict xfail): then the summary counts it as failed and the row is a fail.
_PY_STATUS_OF = {"passed": "pass", "failed": "fail", "error": "error", "skipped": "skip",
                 "xfailed": "skip", "xpassed": "pass"}


def parse_pytest_verbose(text: str):
    """Return the rows (summary word, ID) of the result lines. The `short test summary info`
    section repeats IDs, so reading stops there."""
    rows = []
    for line in text.splitlines():
        if _PY_SHORT.match(line):
            break
        match = _PY_ROW.match(line) or _PY_XDIST.match(line)
        if match:
            rows.append((_PY_KIND_OF[match.group("word")], clean_id(match.group("id"))))
    return rows


def read_pytest_summary(text: str):
    """Return the counts of the one final pytest summary line, or raise SummaryError."""
    found = [m for m in map(_PY_FINAL.match, text.splitlines()) if m]
    if len(found) != 1:
        n = "no" if not found else str(len(found))
        raise SummaryError(f"{_MISMATCH}{n} pytest summary line, expected exactly one")
    counts = dict.fromkeys(_PY_KINDS, 0)
    for part in found[0].group("parts").split(", "):
        number, _, word = part.partition(" ")
        word = "error" if word == "errors" else word
        if word in counts:
            counts[word] += int(number)
    return counts


def check_pytest(text: str, rows):
    """Return the rows with a status, after they match the final summary line of pytest."""
    counts = read_pytest_summary(text)
    parsed = dict.fromkeys(_PY_KINDS, 0)
    for kind, _ in rows:
        parsed[kind] += 1
    if counts["xpassed"] == 0 and parsed["xpassed"]:
        parsed["failed"] += parsed["xpassed"]
        parsed["xpassed"] = 0
        rows = [("failed" if kind == "xpassed" else kind, tid) for kind, tid in rows]
    differ = [f"{k} parsed {parsed[k]}, summary {counts[k]}" for k in _PY_KINDS if parsed[k] != counts[k]]
    if differ:
        raise SummaryError(_MISMATCH + "; ".join(differ))
    return [(_PY_STATUS_OF[kind], tid) for kind, tid in rows]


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
    if args.command_ends is not None and (not args.command_ends or args.format != "unittest-verbose"):
        raise ReportError("--command-ends needs byte offsets and unittest-verbose")
    if args.format == "unittest-verbose":
        rows = unittest_inventory(args.source, args.command_ends)
    elif args.format == "pytest-verbose":
        text = read_text(args.source)
        rows = parse_pytest_verbose(text)
        if rows:
            rows = check_pytest(text, rows)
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
    col.add_argument("format", choices=("unittest-verbose", "pytest-verbose", "junit", "lines"))
    col.add_argument("source")
    col.add_argument("--out")
    col.add_argument("--command-ends", help="comma-separated end offsets in the driver log, in bytes")
    cmp_ = sub.add_parser("compare")
    cmp_.add_argument("before")
    cmp_.add_argument("after")
    cmp_.add_argument("--retired")
    args = parser.parse_args(argv)
    try:
        return cmd_collect(args) if args.command == "collect" else cmd_compare(args)
    except SummaryError as exc:
        print(exc, file=sys.stderr)
        return 2
    except ReportError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Assign each target of the owner inventory to a rollout shape and write wave manifests.

Run me when: the owner approved the fleet (step 17) and you must plan the waves of step 18,
or you changed the rollout table of plans/archive/test-scheduling/rollout.md.

The operator runs this tool. It reads the runtime directory and writes only there.
The inventory, the audit facts and the manifests stay outside Git.

Runtime directory (default: $RALPH_WORK/ralph-looper/test-scheduling):
  operator/owner-decisions.json   deferred.repos and exempt.repos (exists already)
  operator/inventory.tsv          header: repo, base, archived, running_plan
                                  archived and running_plan are yes or no
  audit/<repo>.facts              one `key: value` on each line:
                                  suite-kind      docker | host | content | none
                                  suite-seconds   median seconds of the full suite (number)
                                  hosted-tests    yes | no   (no: tests that hosted CI does not run)
Outputs:
  operator/assignment.tsv         repo, shape, reason (one row for each inventory row)
  operator/waves/<prefix>-<n>.tsv one wave manifest for each group of --wave-size seeded targets
                                  (the format of docs/fanout.md)

Usage:
  python3 -I render.py [--work DIR] [--threshold SECONDS] [--wave-size N] [--prefix NAME]
  python3 -I render.py --self-test

Shapes with a seed (seeds/fleet/<shape>): long-suite, short-suite, docker-suite,
content-book, no-exec, no-hosted. Shapes without a seed: deferred, exempt, excluded.
A target that has a running plan is `deferred` with a reason that names the plan.
"""
import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path

DEFAULT_THRESHOLD = 60.0  # seconds. See records/pilot-lessons.md, "Recommendation".
DEFAULT_WAVE_SIZE = 3
SEEDED = ("long-suite", "short-suite", "docker-suite", "content-book", "no-exec", "no-hosted")
UNSEEDED = ("deferred", "exempt", "excluded")
SHAPES = SEEDED + UNSEEDED
KINDS = ("docker", "host", "content", "none")
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
CHILD_PLAN = "test-levels"


class RenderError(Exception):
    pass


def read_facts(text):
    facts = {}
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, sep, value = line.partition(":")
        if not sep:
            raise RenderError("bad facts line: %r" % line)
        facts[key.strip()] = value.strip()
    return facts


def read_inventory(text):
    rows = []
    header = None
    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        cells = line.split("\t")
        if header is None:
            header = cells
            for need in ("repo", "base", "archived", "running_plan"):
                if need not in header:
                    raise RenderError("inventory has no column %r" % need)
            continue
        if len(cells) != len(header):
            raise RenderError("inventory row has %d cells, expected %d: %r" % (len(cells), len(header), line))
        row = dict(zip(header, cells))
        if not REPO_RE.match(row["repo"]):
            raise RenderError("bad repository name: %r" % row["repo"])
        for key in ("archived", "running_plan"):
            if row[key] not in ("yes", "no"):
                raise RenderError("%s of %s must be yes or no" % (key, row["repo"]))
        rows.append(row)
    if header is None:
        raise RenderError("inventory is empty")
    names = [r["repo"] for r in rows]
    if len(set(names)) != len(names):
        raise RenderError("inventory has a repository twice")
    return rows


def assign(row, facts, deferred, exempt, threshold):
    """Return (shape, reason) for one inventory row. The order of the rules is the contract."""
    repo = row["repo"]
    if row["archived"] == "yes":
        return "excluded", "archived, read-only"
    if repo in deferred:
        return "deferred", "deferred by the owner"
    if repo in exempt:
        return "exempt", "exempt by the owner"
    if row["running_plan"] == "yes":
        return "deferred", "a plan runs here; start no child beside it"
    if facts is None:
        raise RenderError("no audit facts for %s" % repo)
    kind = facts.get("suite-kind")
    if kind not in KINDS:
        raise RenderError("%s: suite-kind must be one of %s" % (repo, ", ".join(KINDS)))
    hosted = facts.get("hosted-tests")
    if hosted not in ("yes", "no"):
        raise RenderError("%s: hosted-tests must be yes or no" % repo)
    if kind == "none":
        return "no-exec", "no executable suite"
    if kind == "content":
        return "content-book", "gate is a build check or an exercise inventory"
    if hosted == "no":
        return "no-hosted", "tests that hosted CI does not run"
    if kind == "docker":
        return "docker-suite", "tests run through the Docker script"
    try:
        seconds = float(facts["suite-seconds"])
    except (KeyError, ValueError):
        raise RenderError("%s: suite-seconds must be a number" % repo)
    if seconds >= threshold:
        return "long-suite", "suite %.1f s is at least %.1f s" % (seconds, threshold)
    return "short-suite", "suite %.1f s is under %.1f s" % (seconds, threshold)


def assign_all(rows, facts_by_repo, deferred, exempt, threshold):
    out = []
    for row in rows:
        shape, reason = assign(row, facts_by_repo.get(row["repo"]), deferred, exempt, threshold)
        out.append({"repo": row["repo"], "base": row["base"], "shape": shape, "reason": reason})
    return out


def wave_rows(assignments, wave_size):
    """Group the seeded targets into waves of at most wave_size, in inventory order."""
    seeded = [a for a in assignments if a["shape"] in SEEDED]
    return [seeded[i:i + wave_size] for i in range(0, len(seeded), wave_size)]


def wave_text(prefix, number, group):
    lines = [
        "# Wave %s-%d of the test-scheduling rollout. Written by plans/archive/test-scheduling/fleet/render.py." % (prefix, number),
        "# Keep this file outside Git. Run: python3 lib/fanout.py ready --plan-dir plans/archive/test-scheduling --wave %s-%d" % (prefix, number),
        "repo\tbase\tchild_plan\tmode\tsource\trun",
    ]
    for a in group:
        lines.append("\t".join([a["repo"], a["base"], CHILD_PLAN, "seed", "seeds/fleet/" + a["shape"], "yes"]))
    return "\n".join(lines) + "\n"


def assignment_text(assignments):
    lines = ["repo\tshape\treason"]
    lines += ["%s\t%s\t%s" % (a["repo"], a["shape"], a["reason"]) for a in assignments]
    return "\n".join(lines) + "\n"


def load_decisions(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return set(data.get("deferred", {}).get("repos", [])), set(data.get("exempt", {}).get("repos", []))


def render(work, threshold, wave_size, prefix):
    work = Path(work)
    deferred, exempt = load_decisions(work / "operator" / "owner-decisions.json")
    rows = read_inventory((work / "operator" / "inventory.tsv").read_text(encoding="utf-8"))
    facts = {}
    for row in rows:
        path = work / "audit" / (row["repo"] + ".facts")
        if path.is_file():
            facts[row["repo"]] = read_facts(path.read_text(encoding="utf-8"))
    assignments = assign_all(rows, facts, deferred, exempt, threshold)
    out = work / "operator"
    (out / "waves").mkdir(parents=True, exist_ok=True)
    (out / "assignment.tsv").write_text(assignment_text(assignments), encoding="utf-8")
    waves = wave_rows(assignments, wave_size)
    for number, group in enumerate(waves, 1):
        (out / "waves" / ("%s-%d.tsv" % (prefix, number))).write_text(wave_text(prefix, number, group), encoding="utf-8")
    counts = {}
    for a in assignments:
        counts[a["shape"]] = counts.get(a["shape"], 0) + 1
    print("rendered %d targets, %d waves" % (len(assignments), len(waves)))
    for shape in SHAPES:
        if shape in counts:
            print("  %-13s %d" % (shape, counts[shape]))
    return assignments


def self_test():
    inv = "\n".join([
        "repo\tbase\tarchived\trunning_plan",
        "svc-long\tmain\tno\tno",
        "svc-short\tmain\tno\tno",
        "svc-docker\tmain\tno\tno",
        "book-a\tmaster\tno\tno",
        "docs-only\tmain\tno\tno",
        "svc-nohosted\tmain\tno\tno",
        "svc-running\tmain\tno\tyes",
        "owner-deferred\tmain\tno\tno",
        "owner-exempt\tmain\tno\tno",
        "old-repo\tmain\tyes\tno",
    ]) + "\n"
    facts = {
        "svc-long": "suite-kind: host\nsuite-seconds: 300\nhosted-tests: yes\n",
        "svc-short": "suite-kind: host\nsuite-seconds: 12.5\nhosted-tests: yes\n",
        "svc-docker": "suite-kind: docker\nsuite-seconds: 62\nhosted-tests: yes\n",
        "book-a": "suite-kind: content\nsuite-seconds: 5\nhosted-tests: yes\n",
        "docs-only": "suite-kind: none\nhosted-tests: yes\n",
        "svc-nohosted": "suite-kind: host\nsuite-seconds: 90\nhosted-tests: no\n",
    }
    decisions = {"deferred": {"repos": ["owner-deferred"]}, "exempt": {"repos": ["owner-exempt"]}}
    expect = {
        "svc-long": "long-suite", "svc-short": "short-suite", "svc-docker": "docker-suite",
        "book-a": "content-book", "docs-only": "no-exec", "svc-nohosted": "no-hosted",
        "svc-running": "deferred", "owner-deferred": "deferred", "owner-exempt": "exempt",
        "old-repo": "excluded",
    }
    failures = []
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "operator").mkdir()
        (work / "audit").mkdir()
        (work / "operator" / "inventory.tsv").write_text(inv, encoding="utf-8")
        (work / "operator" / "owner-decisions.json").write_text(json.dumps(decisions), encoding="utf-8")
        for repo, text in facts.items():
            (work / "audit" / (repo + ".facts")).write_text(text, encoding="utf-8")
        got = {a["repo"]: a["shape"] for a in render(work, DEFAULT_THRESHOLD, 4, "wave")}
        for repo, shape in expect.items():
            if got.get(repo) != shape:
                failures.append("%s: expected %s, got %s" % (repo, shape, got.get(repo)))
        for shape in SEEDED:
            if shape not in got.values():
                failures.append("no synthetic row for shape %s" % shape)
        seen = []
        for path in sorted((work / "operator" / "waves").glob("wave-*.tsv")):
            rows = [l for l in path.read_text(encoding="utf-8").splitlines() if l and not l.startswith("#")]
            if rows[0] != "repo\tbase\tchild_plan\tmode\tsource\trun":
                failures.append("%s: bad header" % path.name)
            for line in rows[1:]:
                cells = line.split("\t")
                if len(cells) != 6 or cells[3] != "seed" or not cells[4].startswith("seeds/fleet/"):
                    failures.append("%s: bad row %r" % (path.name, line))
                seen.append(cells[0])
        if sorted(seen) != sorted(r for r, s in expect.items() if s in SEEDED):
            failures.append("wave manifests do not hold exactly the seeded targets: %r" % seen)
        if len(set(seen)) != len(seen):
            failures.append("a repository is in two waves")
        if len(list((work / "operator" / "waves").glob("wave-*.tsv"))) != 2:
            failures.append("6 seeded targets with wave size 4 must give 2 waves")
        # the threshold edge: equal goes to long-suite
        edge = assign({"repo": "x", "archived": "no", "running_plan": "no"},
                      {"suite-kind": "host", "suite-seconds": "60", "hosted-tests": "yes"}, set(), set(), 60.0)
        if edge[0] != "long-suite":
            failures.append("a suite equal to the threshold must be long-suite")
        # bad input must fail, not guess
        for bad in ("repo\tbase\tarchived\trunning_plan\nbad name\tmain\tno\tno\n",
                    "repo\tbase\tarchived\trunning_plan\na\tmain\tmaybe\tno\n",
                    "repo\tbase\tarchived\trunning_plan\na\tmain\tno\tno\na\tmain\tno\tno\n"):
            try:
                read_inventory(bad)
                failures.append("bad inventory accepted: %r" % bad)
            except RenderError:
                pass
        try:
            assign({"repo": "y", "archived": "no", "running_plan": "no"}, None, set(), set(), 60.0)
            failures.append("a target without audit facts was assigned")
        except RenderError:
            pass
    if failures:
        for line in failures:
            print("FAIL " + line, file=sys.stderr)
        return 1
    print("self-test ok: %d shapes" % len(SHAPES))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Assign targets to shapes and write wave manifests.")
    parser.add_argument("--work", help="runtime directory of the plan (default $RALPH_WORK/ralph-looper/test-scheduling)")
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD, help="seconds between short and long suite")
    parser.add_argument("--wave-size", type=int, default=DEFAULT_WAVE_SIZE)
    parser.add_argument("--prefix", default="fleet")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    work = args.work
    if not work:
        base = os.environ.get("RALPH_WORK")
        if not base:
            print("set RALPH_WORK or give --work", file=sys.stderr)
            return 2
        work = os.path.join(base, "ralph-looper", "test-scheduling")
    if args.wave_size < 1:
        print("--wave-size must be 1 or more", file=sys.stderr)
        return 2
    try:
        render(work, args.threshold, args.wave_size, args.prefix)
    except (RenderError, OSError, ValueError) as exc:
        print("render: %s" % exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Check that each repository of the owner inventory has one recorded result.

Run me when: you must prove criterion 9 of plans/archive/test-scheduling/plan.md (step 19 and step 20),
or the owner inventory, a fan-out record or a publication receipt changed.

The operator data stays outside Git. The tool reads:
  operator/owner-inventory.tsv   repo, archived, visibility, refreshed_on (the denominator)
  operator/owner-decisions.json  deferred.repos and exempt.repos
  operator/assignment.tsv        repo, shape, reason (from fleet/render.py)
  operator/receipts/<repo>.json  one publication receipt for each published child
  fanout/test-scheduling/<wave>/targets/<repo>.json   the fan-out records
  the fetched default branch of each published target, in $REPOS_ROOT/<repo>

Results: adopted, declaration only, not applicable, deferred, exempt, excluded, outstanding.
  adopted           the declaration validates and the parity test is on the default branch
  declaration only  the declaration validates, no parity test (nothing in hosted CI to compare)
  not applicable    no declaration, and the child record says `declaration: not-applicable`
  outstanding       a published target without a usable declaration, or the runner itself
                    before its declaration is on its default branch

The tool fails for a repository without a row, a repository with two rows, a missing receipt,
a bad receipt and an inventory that is older than --max-age-days. It prints counts only.
--rows also prints one line for each repository (names: for the operator, not for Git).

Usage: python3 -I check_coverage.py [--work DIR] [--repos DIR] [--today YYYY-MM-DD]
                                    [--max-age-days N] [--rows]
Exit: 0 all repositories accounted for, 1 a check failed, 2 bad input or setup.
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

RESULTS = ("adopted", "declaration only", "not applicable", "deferred", "exempt", "excluded", "outstanding")
PLAN = "test-scheduling"
SELF_REPO = "ralph-looper"
MAX_AGE_DAYS = 14
NAME = re.compile(r"^[A-Za-z0-9_.-]+$")
SHA = re.compile(r"^[0-9a-f]{40}$")
RECEIPT_KEYS = ("repo", "pr", "verified_head", "accepted_tree", "merge_commit", "merged_tree",
                "default_branch", "checks", "published_on")
DECLARATION = "test-levels.toml"
PARITY = "tests/test_levels_parity.py"
CHILD_RECORD = "plans/test-levels/records/declare.md"


class Setup(Exception):
    """Bad input or setup: exit 2."""


def read_tsv(text, need):
    header = None
    rows = []
    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        cells = line.split("\t")
        if header is None:
            header = cells
            for key in need:
                if key not in header:
                    raise Setup("no column %r" % key)
            continue
        if len(cells) != len(header):
            raise Setup("row has %d cells, expected %d" % (len(cells), len(header)))
        rows.append(dict(zip(header, cells)))
    if header is None:
        raise Setup("empty table")
    for row in rows:
        if not NAME.match(row["repo"]):
            raise Setup("bad repository name %r" % row["repo"])
    return rows


def sources_of(rows):
    """repo -> number of rows."""
    count = {}
    for row in rows:
        count[row["repo"]] = count.get(row["repo"], 0) + 1
    return count


def check_receipt(repo, receipt):
    """Return a list of problems with one publication receipt."""
    bad = []
    for key in RECEIPT_KEYS:
        if key not in receipt:
            bad.append("receipt has no %s" % key)
    if bad:
        return bad
    if str(receipt["repo"]).rsplit("/", 1)[-1] != repo:
        bad.append("receipt names another repository")
    for key in ("verified_head", "accepted_tree", "merge_commit", "merged_tree"):
        if not SHA.match(str(receipt[key])):
            bad.append("receipt %s is not a full hash" % key)
    if receipt["accepted_tree"] != receipt["merged_tree"]:
        bad.append("merged tree differs from the accepted tree")
    checks = receipt["checks"]
    if not isinstance(checks, list) or not checks:
        bad.append("receipt has no checks")
    elif any(c.get("s") != "completed" or c.get("c") != "success" for c in checks):
        bad.append("a check did not complete with success")
    return bad


def evaluate(inventory, decisions, assignment, records, receipts, reader, today, max_age_days=MAX_AGE_DAYS):
    """Return (results, errors). results: repo -> (result, evidence).

    records: repo -> list of (wave, record) from the fan-out directory.
    receipts: repo -> receipt dict.
    reader(repo, receipt) -> dict with keys: published, declaration (valid|invalid|absent),
    parity (bool), not_applicable (bool). The real reader reads the fetched default branch.
    """
    errors = []
    names = sources_of(inventory)
    for repo, n in sorted(names.items()):
        if n > 1:
            errors.append("%s: two rows in the inventory" % repo)
    ages = set()
    for row in inventory:
        try:
            ages.add(datetime.date.fromisoformat(row["refreshed_on"]))
        except ValueError:
            errors.append("%s: refreshed_on is not a date" % row["repo"])
    if ages:
        old = min(ages)
        if (today - old).days > max_age_days or old > today:
            errors.append("inventory is stale: refreshed %s, today %s, limit %d days" % (old, today, max_age_days))
    deferred = set(decisions.get("deferred", {}).get("repos", []))
    exempt = set(decisions.get("exempt", {}).get("repos", []))
    for repo in sorted(deferred & exempt):
        errors.append("%s: both deferred and exempt" % repo)
    shape_rows = sources_of(assignment)
    shape = {r["repo"]: r["shape"] for r in assignment}
    for repo, n in sorted(shape_rows.items()):
        if n > 1:
            errors.append("%s: two rows in the assignment" % repo)
    results = {}
    for row in inventory:
        repo = row["repo"]
        if repo in results:
            continue
        recs = records.get(repo, [])
        if len(recs) > 1:
            errors.append("%s: fan-out records in %d waves" % (repo, len(recs)))
        if row["archived"] == "yes":
            results[repo] = ("excluded", "archived")
        elif repo in exempt:
            results[repo] = ("exempt", "owner decision")
        elif repo in deferred:
            results[repo] = ("deferred", "owner decision")
        elif shape.get(repo) == "deferred":
            results[repo] = ("deferred", "assignment: " + "a plan runs here")
        elif repo == SELF_REPO:
            info = reader(repo, None)
            if info["declaration"] == "valid" and info["parity"]:
                results[repo] = ("adopted", "declaration on the default branch")
            else:
                results[repo] = ("outstanding", "declaration is not on the default branch; published with the plan")
        elif not recs and repo not in receipts:
            if repo in shape:
                results[repo] = ("outstanding", "assignment %s, no fan-out record and no receipt" % shape[repo])
            else:
                errors.append("%s: no row (no decision, assignment, record or receipt)" % repo)
        elif not recs:
            errors.append("%s: receipt without a fan-out record" % repo)
        else:
            wave, rec = recs[0]
            if rec.get("status") != "done" or rec.get("exit_code") != 0:
                errors.append("%s: fan-out record of %s is not done" % (repo, wave))
                continue
            receipt = receipts.get(repo)
            if receipt is None:
                errors.append("%s: missing receipt" % repo)
                continue
            problems = check_receipt(repo, receipt)
            if problems:
                errors.append("%s: %s" % (repo, "; ".join(problems)))
                continue
            info = reader(repo, receipt)
            if not info["published"]:
                errors.append("%s: the merge of the receipt is not on the fetched default branch" % repo)
                continue
            evidence = "wave %s, PR %s" % (wave, str(receipt["pr"]).rsplit("/", 1)[-1])
            if info["declaration"] == "invalid":
                errors.append("%s: the declaration on the default branch does not validate" % repo)
            elif info["declaration"] == "valid" and info["parity"]:
                results[repo] = ("adopted", evidence + ", declaration valid, parity test present")
            elif info["declaration"] == "valid":
                results[repo] = ("declaration only", evidence + ", declaration valid, no parity test")
            elif info["not_applicable"]:
                results[repo] = ("not applicable", evidence + ", child record says not-applicable")
            else:
                results[repo] = ("outstanding", evidence + ", no declaration and no not-applicable record")
    for repo in sorted(set(shape) | set(records) | set(receipts)):
        if repo not in names:
            errors.append("%s: a row outside the inventory" % repo)
    return results, errors


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)


def git_show(repo, ref, path):
    out = git(repo, "show", "%s:%s" % (ref, path))
    return out.stdout if out.returncode == 0 else None


def make_reader(repos_root, lib_dir):
    sys.path.insert(0, str(lib_dir))
    import levels  # the validator of this repository

    def reader(repo, receipt):
        path = Path(repos_root) / repo
        info = {"published": False, "declaration": "absent", "parity": False, "not_applicable": False}
        if not (path / ".git").exists():
            return info
        if receipt is None:
            branch = "main"
        else:
            branch = receipt["default_branch"]
        tip = "refs/remotes/origin/" + branch
        if git(path, "rev-parse", "--verify", "--quiet", tip + "^{commit}").returncode != 0:
            return info
        if receipt is not None:
            commit = receipt["merge_commit"]
            if git(path, "merge-base", "--is-ancestor", commit, tip).returncode != 0:
                return info
            tree = git(path, "rev-parse", commit + "^{tree}")
            if tree.returncode != 0 or tree.stdout.strip() != receipt["merged_tree"]:
                return info
        info["published"] = True
        text = git_show(path, tip, DECLARATION)
        if text is not None:
            with tempfile.TemporaryDirectory() as tmp:
                file = Path(tmp) / DECLARATION
                file.write_text(text, encoding="utf-8")
                try:
                    levels.load(file)
                    info["declaration"] = "valid"
                except Exception:
                    info["declaration"] = "invalid"
        info["parity"] = git_show(path, tip, PARITY) is not None
        record = git_show(path, tip, CHILD_RECORD) or ""
        lines = record.splitlines()
        info["not_applicable"] = ("declaration: not-applicable" in lines
                                  and any(l.startswith("reason: ") and len(l) > 8 for l in lines))
        return info

    return reader


def load_records(fanout_dir):
    records = {}
    fanout_dir = Path(fanout_dir)
    if not fanout_dir.is_dir():
        return records
    for wave in sorted(p for p in fanout_dir.iterdir() if (p / "targets").is_dir()):
        for file in sorted((wave / "targets").glob("*.json")):
            rec = json.loads(file.read_text(encoding="utf-8"))
            records.setdefault(file.stem, []).append((wave.name, rec))
    return records


def load_receipts(directory):
    receipts = {}
    directory = Path(directory)
    if directory.is_dir():
        for file in sorted(directory.glob("*.json")):
            receipts[file.stem] = json.loads(file.read_text(encoding="utf-8"))
    return receipts


def count_line(results):
    counts = {name: 0 for name in RESULTS}
    for result, _ in results.values():
        counts[result] += 1
    return counts


def run(work, fanout_dir, repos_root, lib_dir, today, max_age_days):
    op = Path(work) / "operator"
    try:
        inventory = read_tsv((op / "owner-inventory.tsv").read_text(encoding="utf-8"),
                             ("repo", "archived", "visibility", "refreshed_on"))
        assignment = read_tsv((op / "assignment.tsv").read_text(encoding="utf-8"), ("repo", "shape", "reason"))
        decisions = json.loads((op / "owner-decisions.json").read_text(encoding="utf-8"))
        records = load_records(fanout_dir)
        receipts = load_receipts(op / "receipts")
    except (OSError, ValueError, Setup) as exc:
        raise Setup("cannot read the operator data: %s" % exc)
    for row in inventory:
        if row["archived"] not in ("yes", "no"):
            raise Setup("archived of %s must be yes or no" % row["repo"])
    reader = make_reader(repos_root, lib_dir)
    results, errors = evaluate(inventory, decisions, assignment, records, receipts, reader, today, max_age_days)
    return inventory, results, errors


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--work", help="runtime directory of the plan (default $RALPH_WORK/ralph-looper/%s)" % PLAN)
    parser.add_argument("--repos", help="directory of the clones (default $REPOS_ROOT)")
    parser.add_argument("--today", help="date to measure the age of the inventory (default: today, UTC)")
    parser.add_argument("--max-age-days", type=int, default=MAX_AGE_DAYS)
    parser.add_argument("--rows", action="store_true", help="also print one line for each repository")
    args = parser.parse_args(argv)
    ralph_work = os.environ.get("RALPH_WORK") or str(Path.home() / "repo-work")
    work = args.work or os.path.join(ralph_work, SELF_REPO, PLAN)
    repos = args.repos or os.environ.get("REPOS_ROOT") or str(Path.home() / "repos")
    fanout_dir = os.path.join(ralph_work, "fanout", PLAN)
    if args.today:
        try:
            today = datetime.date.fromisoformat(args.today)
        except ValueError:
            print("coverage: --today must be YYYY-MM-DD", file=sys.stderr)
            return 2
    else:
        today = datetime.datetime.now(datetime.timezone.utc).date()
    lib_dir = Path(__file__).resolve().parents[4] / "lib"
    try:
        inventory, results, errors = run(work, fanout_dir, repos, lib_dir, today, args.max_age_days)
    except Setup as exc:
        print("coverage: %s" % exc, file=sys.stderr)
        return 2
    counts = count_line(results)
    for error in errors:
        print("FAIL " + error, file=sys.stderr)
    print("denominator %d" % len({r["repo"] for r in inventory}))
    for name in RESULTS:
        print("%-16s %d" % (name, counts[name]))
    print("rows %d of %d" % (len(results), len({r["repo"] for r in inventory})))
    if args.rows:
        for repo in sorted(results):
            print("%s\t%s\t%s" % (repo, results[repo][0], results[repo][1]))
    if errors:
        return 1
    print("coverage: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())

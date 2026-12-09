#!/usr/bin/env python3
"""Verify the plan preflight rollout. It recomputes results and does not use the renderer.

Run me when: a gate of run-reliability checks the rollout.

Commands: inventory | wave pilot | wave fleet | prepared-fleet | coverage
The gate fails on missing, stale or contradictory evidence.
"""
from __future__ import annotations

import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

import rolloutlib as lib
from rolloutlib import RolloutError, require

DISPOSITIONS = ("current", "adopt", "excluded", "outstanding")


def frozen(cfg: lib.Config) -> tuple[dict, dict]:
    """Return the frozen inventory and the snapshot. The snapshot gives the denominator."""
    snapshot = lib.read_snapshot(cfg.snapshot)
    freeze = lib.load(cfg.freeze, "freeze record")
    inventory = lib.load(cfg.inventory, "frozen inventory")
    require(freeze.get("snapshot_sha256") == lib.sha256(cfg.snapshot.read_bytes()),
            "digest mismatch: the owner snapshot differs from the freeze")
    require(freeze.get("inventory_sha256") == lib.sha256(cfg.inventory.read_bytes()),
            "digest mismatch: the frozen inventory changed")
    rows = inventory.get("rows") or []
    count = Counter(row.get("id") for row in rows)
    expected = {repo["id"]: repo for repo in snapshot["repositories"]}
    require(not set(expected) - set(count), f"omitted identities: {len(set(expected) - set(count))}")
    require(set(count) == set(expected) and all(n == 1 for n in count.values()),
            "the inventory has a duplicate or unknown identity")
    for row in rows:
        source = expected[row["id"]]
        require(all(row.get(k) == source[k] for k in ("name", "full_name", "default_branch", "archived")),
                f"{row.get('name')}: row differs from the snapshot")
        require(row.get("disposition") in DISPOSITIONS, f"{row['name']}: no disposition")
        require(row["disposition"] not in ("outstanding", "excluded") or row.get("reason"),
                f"{row['name']}: no reason")
        if row["disposition"] == "excluded":
            decision = lib.exclusion_of(lib.load_decisions(cfg, snapshot), row["id"])
            require(decision and source["archived"] and row["reason"] == decision["reason"],
                    f"{row['name']}: excluded without a valid owner decision")
    return inventory, snapshot


def waves(cfg: lib.Config, inventory: dict) -> dict[str, list[str]]:
    """Check the bundle digests and the manifest schema. Return wave -> target names."""
    path = cfg.bundle / "bundle.json"
    if not path.is_file():
        require(not any((cfg.bundle / "waves").glob("*.tsv")), "wave files without a bundle record")
        return {}
    record = lib.load(path, "bundle record")["waves"]
    history = lib.load(cfg.freeze, "freeze record")["history"]
    on_disk = {p.stem for p in (cfg.bundle / "waves").glob("*.tsv")}
    require(on_disk == set(record), "the wave files differ from the bundle record")
    names = {row["name"] for row in inventory["rows"]}
    result, seen = {}, set()
    for wave, entry in sorted(record.items()):
        require(entry["inventory_sha256"] in history, f"{wave}: rendered from an unknown inventory")
        parts = []
        for item in sorted(entry["files"]):
            file = cfg.bundle / item
            require(file.is_file(), f"{wave}: missing bundle file {item}")
            parts.append(f"{item}\0{lib.sha256(file.read_bytes())}\n")
        require(lib.sha256("".join(parts).encode()) == entry["sha256"], f"{wave}: digest mismatch")
        lines = (cfg.bundle / "waves" / f"{wave}.tsv").read_text(encoding="utf-8").splitlines()
        require(lines and lines[0].split("\t") == ["repo", "base", "child_plan", "mode", "source", "run"],
                f"{wave}: wrong manifest header")
        result[wave] = []
        for line in filter(None, lines[1:]):
            cells = line.split("\t")
            require(len(cells) == 6 and cells[3:] == ["seed", f"seeds/{cells[0]}", "yes"],
                    f"{wave}: an adoption row must use seed and yes")
            require(cells[0] in names, f"{wave}: target is not in the inventory")
            require(cells[0] not in seen, f"duplicate assignment: {cells[0]}")
            seen.add(cells[0])
            result[wave].append(cells[0])
        require(result[wave], f"{wave}: empty wave")
    return result


def check_pilot_size(cfg: lib.Config, inventory: dict, snapshot: dict, in_pilot: list[str]) -> None:
    """The pilot has two targets. An add-to-pilot decision of the owner allows each added target."""
    ids = {row["name"]: row["id"] for row in inventory["rows"]}
    authorized = {d["repo_id"] for d in lib.load_decisions(cfg, snapshot) if d["kind"] == "add-to-pilot"}
    path = cfg.bundle / "bundle.json"
    entry = lib.load(path, "bundle record")["waves"].get("pilot", {}) if path.is_file() else {}
    added = [item.get("name") for item in entry.get("added", [])]
    for name in added:
        require(name in in_pilot and ids.get(name) in authorized,
                f"pilot target {name} was added without an owner decision")
    base = [name for name in in_pilot if name not in added]
    ready = [r for r in inventory["rows"] if r["disposition"] == "adopt"]
    require(len(base) <= 2, f"the pilot has {len(base)} targets without an owner decision: the limit is two")
    require(len(base) >= min(2, len(ready)), "the pilot wave is missing or too small")


def check_decided_adoptions(cfg: lib.Config, inventory: dict, snapshot: dict) -> None:
    """An adopt row that has active plans needs an owner decision that names each plan."""
    named = {d["repo_id"]: set(d["plans"]) for d in lib.load_decisions(cfg, snapshot)
             if d["kind"] == "adopt-with-active-plan"}
    for row in inventory["rows"]:
        if row["disposition"] == "adopt" and row.get("active_plans"):
            require(row.get("decision") == "adopt-with-active-plan"
                    and set(row["active_plans"]) <= named.get(row["id"], set()),
                    f"{row['name']}: adopted with an active plan and no owner decision")


def check_inventory(cfg: lib.Config) -> str:
    pin = lib.load_pin(cfg)
    inventory, snapshot = frozen(cfg)
    check_decided_adoptions(cfg, inventory, snapshot)
    require(inventory.get("pin") == pin["commit"], "the inventory uses a different source pin")
    assigned = waves(cfg, inventory)
    for row in inventory["rows"]:
        repo = cfg.repos / row["name"]
        if row["disposition"] in ("outstanding", "excluded"):
            continue
        require(row.get("base_source") == "remote" and lib.commit_of(repo, row["base_sha"] or "none"),
                f"{row['name']}: the base is not a fetched remote revision")
        require(lib.identity_of(lib.text(repo, "remote", "get-url", "origin")) == row["full_name"].lower(),
                f"{row['name']}: the clone origin differs")
        info = lib.delivered(repo, row["base_sha"], pin)
        require(info == row.get("content"), f"{row['name']}: recorded content differs from the base")
        if row["disposition"] == "current":
            require((row.get("proof") or {}).get("commit") == row["base_sha"],
                    f"{row['name']}: improper success receipt")
            require(lib.prove(repo, row["base_sha"], pin, cfg.runner) == row["proof"],
                    f"{row['name']}: improper success receipt: the proof differs")
    in_pilot = assigned.get("pilot", [])
    check_pilot_size(cfg, inventory, snapshot, in_pilot)
    counts = Counter(row["disposition"] for row in inventory["rows"])
    return (f"inventory: {len(inventory['rows'])} identities, "
            + ", ".join(f"{k} {counts[k]}" for k in DISPOSITIONS) + f", pilot {len(in_pilot)}")


def check_prepared(cfg: lib.Config) -> str:
    inventory, _ = frozen(cfg)
    assigned = waves(cfg, inventory)
    where = {name: wave for wave, names in assigned.items() for name in names}
    counts: Counter = Counter()
    for row in inventory["rows"]:
        wave = where.get(row["name"])
        require(wave or row["disposition"] != "adopt", f"{row['name']}: no wave")
        counts["wave" if wave else row["disposition"]] += 1
    require(sum(counts.values()) == len(inventory["rows"]), "the partition is not complete")
    return f"prepared-fleet: {dict(sorted(counts.items()))}"


def verify_published(cfg: lib.Config, pin: dict, row: dict, child_head: str) -> None:
    """Check one publication receipt against a fresh fetch of the default branch."""
    name, branch = row["name"], row["default_branch"]
    repo = cfg.repos / name
    receipt = lib.load(cfg.receipts / f"{row['id']}.json", f"{name}: publication receipt")
    require(receipt.get("repo_id") == row["id"] and receipt.get("base") == branch
            and receipt.get("child_head") == child_head, f"{name}: improper success receipt (identity or head)")
    ci = receipt.get("ci") or {}
    require(ci.get("conclusion") == "success" and ci.get("head_sha") == child_head,
            f"{name}: missing CI proof")
    lib.git(repo, "fetch", "--quiet", "--no-tags", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}")
    remote = lib.commit_of(repo, f"refs/remotes/origin/{branch}")
    merge = receipt.get("merge_sha") or ""
    require(remote and lib.commit_of(repo, merge or "none") and lib.is_ancestor(repo, merge, remote),
            f"{name}: the merge is not on the default branch")
    if receipt.get("merge") == "squash":
        pr = receipt.get("pr") or {}
        require(pr.get("merged") is True and str(pr.get("repository", "")).lower() == row["full_name"].lower()
                and pr.get("base") == branch and pr.get("head_sha") == child_head
                and pr.get("merge_commit_sha") == merge, f"{name}: the PR metadata contradicts the receipt")
    else:
        require(receipt.get("merge") == "ancestry" and lib.is_ancestor(repo, child_head, merge),
                f"{name}: the child head is not in the merge")
    # Compare all delivered files and run the probes at the fetched head.
    lib.prove(repo, remote, pin, cfg.runner)
    changed = lib.text(repo, "diff", "--name-only", f"{child_head}^{{tree}}", merge, "--",
                       lib.probe.CHECKER, lib.probe.TESTS, lib.probe.FIXTURES, ".github/workflows",
                       "docs/plan-preflight.md")
    require(not changed, f"{name}: delivered files differ from the reviewed child head: {changed}")


def fanout_verify(cfg: lib.Config, wave: str, names: list[str]) -> dict[str, str]:
    """Run the fanout verification. Return the child head of each target."""
    env = dict(os.environ, REPOS_ROOT=str(cfg.repos), RALPH_WORK=str(cfg.work))
    proc = subprocess.run([sys.executable, "-B", str(lib.RUNNER_ROOT / "lib" / "fanout.py"), "verify",
                           "--plan-dir", str(cfg.bundle), "--wave", wave], env=env,
                          capture_output=True, text=True, check=False)
    require(proc.returncode == 0, f"{wave}: fanout verify failed\n{proc.stdout}{proc.stderr}")
    heads = {name: lib.commit_of(cfg.repos / name, f"refs/heads/plan/{lib.CHILD}") for name in names}
    require(all(heads.values()), f"{wave}: a child plan branch is missing")
    return heads


def verify_waves(cfg: lib.Config, pin: dict, inventory: dict, selected: dict[str, list[str]]) -> set[str]:
    rows = {row["name"]: row for row in inventory["rows"]}
    done, errors = set(), []
    for wave, names in sorted(selected.items()):
        try:
            heads = fanout_verify(cfg, wave, names)
        except RolloutError as exc:
            errors.append(str(exc))
            continue
        for name in names:
            try:
                verify_published(cfg, pin, rows[name], heads[name])
                done.add(name)
            except RolloutError as exc:
                errors.append(str(exc))
    require(not errors, "\n".join(errors))
    return done


def check_wave(cfg: lib.Config, kind: str) -> str:
    require(kind in ("pilot", "fleet"), "wave must be pilot or fleet")
    pin = lib.load_pin(cfg)
    inventory, snapshot = frozen(cfg)
    assigned = waves(cfg, inventory)
    if kind == "pilot":
        require(assigned.get("pilot"), "empty pilot")
        check_pilot_size(cfg, inventory, snapshot, assigned["pilot"])
        done = verify_waves(cfg, pin, inventory, {"pilot": assigned["pilot"]})
        return f"wave pilot: {len(done)} published targets verified"
    check_prepared(cfg)
    selected = {w: n for w, n in assigned.items() if w != "pilot"}
    done = verify_waves(cfg, pin, inventory, selected)
    if not selected:
        covered = set(verify_waves(cfg, pin, inventory, {"pilot": assigned["pilot"]} if "pilot" in assigned else {}))
        covered |= {r["name"] for r in inventory["rows"] if r["disposition"] in ("current", "excluded")}
        require(covered == {r["name"] for r in inventory["rows"]},
                "zero fleet waves, but pilot and current targets do not cover the inventory")
    return f"wave fleet: {len(selected)} waves, {len(done)} published targets verified"


def check_coverage(cfg: lib.Config) -> str:
    pin = lib.load_pin(cfg)
    inventory, snapshot = frozen(cfg)
    decisions = lib.load_decisions(cfg, snapshot)
    final = lib.read_snapshot(cfg.final_snapshot)
    require(final["observed_at"] > inventory["observed_at"], "stale evidence: refresh the owner snapshot")
    rows = {row["id"]: row for row in inventory["rows"]}
    require({r["id"] for r in final["repositories"]} == set(rows),
            "the refreshed inventory differs: extend the rollout (additions or removals)")
    assigned = {name: wave for wave, names in waves(cfg, inventory).items() for name in names}
    errors, counts = [], Counter()
    for repo in final["repositories"]:
        row = dict(rows[repo["id"]], default_branch=repo["default_branch"], full_name=repo["full_name"])
        try:
            if row["disposition"] == "excluded":
                # The exclusion holds only while the repository is archived and a decision names it.
                require(repo["archived"] and lib.exclusion_of(decisions, row["id"]),
                        f"{row['name']}: outstanding (no longer archived or no owner decision): reconcile again")
                counts["excluded"] += 1
                continue
            require(not repo["archived"], f"{row['name']}: outstanding (archived)")
            require(repo["name"] == row["name"], f"{row['name']}: renamed: extend the rollout")
            local = cfg.repos / row["name"]
            require(local.is_dir(), f"{row['name']}: outstanding (no clone)")
            head = lib.remote_head(lib.text(local, "remote", "get-url", "origin"),
                                   repo["default_branch"], True, local)
            require(head, f"{row['name']}: outstanding (remote not readable)")
            lib.git(local, "fetch", "--quiet", "--no-tags", "origin", repo["default_branch"])
            if row["name"] in assigned:
                heads = fanout_verify(cfg, assigned[row["name"]],
                                      [n for n, w in assigned.items() if w == assigned[row["name"]]])
                verify_published(cfg, pin, row, heads[row["name"]])
                counts["newly adopted"] += 1
            else:
                lib.prove(local, head, pin, cfg.runner)
                counts["already current"] += 1
        except RolloutError as exc:
            errors.append(str(exc))
    require(not errors, f"coverage: {len(errors)} outstanding of {len(rows)}\n" + "\n".join(errors))
    current = counts["newly adopted"] + counts["already current"]
    return (f"coverage: discovered {len(rows)}, current {current} (newly adopted {counts['newly adopted']}, "
            f"already current {counts['already current']}), excluded {counts['excluded']}, outstanding 0\n"
            + lib.coverage_label(len(rows), counts["excluded"]))


def main(argv: list[str]) -> int:
    commands = {"inventory": check_inventory, "prepared-fleet": check_prepared, "coverage": check_coverage}
    try:
        cfg = lib.Config()
        if len(argv) == 1 and argv[0] in commands:
            print(commands[argv[0]](cfg))
        elif len(argv) == 2 and argv[0] == "wave":
            print(check_wave(cfg, argv[1]))
        else:
            print(__doc__, file=sys.stderr)
            return 2
    except (RolloutError, OSError, KeyError, subprocess.TimeoutExpired) as exc:
        print(f"check_rollout: FAIL {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

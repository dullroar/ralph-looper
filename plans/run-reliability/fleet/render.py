#!/usr/bin/env python3
"""Reconcile the owner inventory and render wave bundles outside Git. Standard library only.

Run me when: the operator or the orchestrator prepares the plan preflight rollout.

Commands:
  pin                    Write pin.json from the Git objects of the template.
  reconcile [--operator] [--refreeze]
                         Freeze one disposition for each repository identity. Without --operator, it
                         reads remotes with no credential. --operator uses the credentials of the operator.
                         An `exclude` owner decision gives an archived repository the disposition `excluded`.
  render pilot [NAME ...] [--replace]
                            Render the pilot wave (two targets by default). --replace sets aside a
                            pilot wave that has no fanout state.
  render pilot --add NAME   Append one target to the pilot wave, even after it ran. It needs an
                            add-to-pilot owner decision. The earlier rows do not change.
  render fleet [--size N] [--replace]
                            Render numbered waves for each target that has no wave. --replace first sets
                            aside each numbered wave that has no fanout state (a recipe change).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import rolloutlib as lib
from rolloutlib import RolloutError, require

SEED = lib.FLEET / "seed"
COLUMNS = "repo\tbase\tchild_plan\tmode\tsource\trun\n"


# ---- pin ----

def make_pin(cfg: lib.Config, commit: str = lib.TEMPLATE_COMMIT) -> dict:
    paths = (lib.probe.CHECKER, lib.probe.TESTS, lib.probe.FIXTURES)
    files = {path: {"blob": oid, "sha256": lib.sha256(lib.blob(cfg.template, oid))}
             for path, oid in lib.files_at(cfg.template, commit, *paths).items()}
    require(lib.probe.CHECKER in files, "the template commit has no checker")
    return {"repository": "repo-template", "commit": commit, "files": files}


# ---- reconcile ----

def find_clones(cfg: lib.Config) -> dict[str, list[Path]]:
    clones: dict[str, list[Path]] = {}
    for path in sorted(cfg.repos.iterdir()):
        if path.is_dir() and not path.is_symlink() and (path / ".git").exists():
            url = lib.text(path, "remote", "get-url", "origin")
            if url:
                clones.setdefault(lib.identity_of(url), []).append(path)
    return clones


def registry_names(path: Path) -> set[str]:
    if not path.is_file():
        return set()
    rows = [line.split("|")[1].strip() for line in path.read_text(encoding="utf-8").splitlines()
            if line.startswith("|") and line.count("|") > 2]
    return {name for name in rows if name != "Repo" and set(name) - set("- :")}


def classify(cfg: lib.Config, pin: dict, repo: dict, clones: list[Path], operator: bool,
             allowed_plans: dict[int, set[str]] | None = None,
             excluded: dict[int, str] | None = None) -> dict:
    row = {k: repo[k] for k in ("id", "name", "full_name", "visibility", "default_branch", "archived")}
    canonical = cfg.repos / repo["name"]
    row.update(base_sha="", base_source="", aliases=[p.name for p in clones if p != canonical],
               disposition="outstanding", reason="", content=None, proof=None, active_plans=[], decision="")

    def outstanding(reason: str) -> dict:
        row["reason"] = reason
        return row

    if repo["archived"]:
        if repo["id"] in (excluded or {}):
            row.update(disposition="excluded", reason=excluded[repo["id"]], decision="exclude")
            return row
        return outstanding("archived")
    if not clones:
        return outstanding("missing clone: stage a clean clone")
    if canonical not in clones or not (canonical / ".git").is_dir():
        return outstanding("noncanonical checkout: stage a clean clone")
    branch = repo["default_branch"]
    url = lib.text(canonical, "remote", "get-url", "origin") if operator else repo["clone_url"]
    head = lib.remote_head(url, branch, operator, canonical)
    if head:
        row.update(base_sha=head, base_source="remote")
    else:
        row.update(base_sha=lib.commit_of(canonical, f"refs/remotes/origin/{branch}"),
                   base_source="tracking-ref")
        return outstanding("inaccessible remote or missing default branch: verify with operator credentials")
    if not lib.commit_of(canonical, head):
        return outstanding("clone is behind: fetch the default branch")
    row["content"] = info = lib.delivered(canonical, head, pin)
    row["active_plans"] = lib.active_plans(cfg, canonical, repo["name"], head)
    if info["state"] == "complete" and info["ci"]:
        try:
            row["proof"] = lib.prove(canonical, head, pin, cfg.runner)
            row["disposition"] = "current"
            return row
        except RolloutError as exc:
            return outstanding(f"checker is present but a proof fails: {str(exc).splitlines()[0]}")
    if info["state"] == "divergent":
        return outstanding("divergent checker: review the differences before replacement")
    if row["active_plans"]:
        if not set(row["active_plans"]) <= (allowed_plans or {}).get(repo["id"], set()):
            return outstanding("busy: an active plan, use a catch-up wave")
        row["decision"] = "adopt-with-active-plan"
    if lib.text(canonical, "status", "--porcelain", "--untracked-files=all"):
        return outstanding("busy: dirty checkout")
    if lib.commit_of(canonical, f"refs/heads/{branch}") != head:
        return outstanding("local default branch differs from the remote: update or stage a clean clone")
    if lib.files_at(canonical, head, f"plans/{lib.CHILD}"):
        return outstanding(f"base already has plans/{lib.CHILD}")
    row["disposition"] = "adopt"
    return row


def reconcile(cfg: lib.Config, operator: bool = False, refreeze: bool = False) -> dict:
    snapshot = lib.read_snapshot(cfg.snapshot)
    pin = lib.load_pin(cfg)
    if cfg.freeze.is_file() and not refreeze:
        freeze = lib.load(cfg.freeze, "freeze record")
        require(freeze["snapshot_sha256"] == lib.sha256(cfg.snapshot.read_bytes()),
                "the owner snapshot changed after the freeze (use --refreeze)")
        require(freeze["inventory_sha256"] == lib.sha256(cfg.inventory.read_bytes()),
                "the frozen inventory changed (digest mismatch)")
        return lib.load(cfg.inventory, "frozen inventory")
    decisions = lib.load_decisions(cfg, snapshot)
    allowed = {d["repo_id"]: set(d["plans"]) for d in decisions if d["kind"] == "adopt-with-active-plan"}
    # An exclusion is valid for an archived row only. A row that an earlier freeze excluded and that is not
    # archived any more is classified again. Any other exclusion of a row that is not archived is an error.
    archived = {r["id"] for r in snapshot["repositories"] if r["archived"]}
    before = {r["id"] for r in lib.load(cfg.inventory, "frozen inventory")["rows"]
              if r.get("disposition") == "excluded"} if cfg.inventory.is_file() else set()
    excluded = {}
    for d in decisions:
        if d["kind"] == "exclude":
            require(d["repo_id"] in archived or d["repo_id"] in before,
                    f"owner decision record: {d['name']} is not archived, so it cannot be excluded")
            if d["repo_id"] in archived:
                excluded[d["repo_id"]] = d["reason"]
    clones = find_clones(cfg)
    rows = [classify(cfg, pin, repo, clones.get(repo["full_name"].lower(), []), operator, allowed, excluded)
            for repo in sorted(snapshot["repositories"], key=lambda r: r["id"])]
    names = {r["name"] for r in rows}
    registry = registry_names(cfg.registry)
    known = {r["full_name"].lower() for r in rows}
    inventory = {
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "observed_at": snapshot["observed_at"], "pin": pin["commit"],
        "runner_revision": lib.commit_of(lib.RUNNER_ROOT, "HEAD"),
        "registry_only": sorted(registry - names), "snapshot_only": sorted(names - registry),
        "unowned_origins": sorted(set(clones) - known), "rows": rows,
        "decisions_sha256": lib.sha256(cfg.decisions.read_bytes()) if decisions else None,
    }
    history = list(lib.load(cfg.freeze, "freeze record")["history"]) if cfg.freeze.is_file() else []
    lib.dump(cfg.inventory, inventory)
    digest = lib.sha256(cfg.inventory.read_bytes())
    lib.dump(cfg.root / "history" / f"{digest}.json", inventory)
    lib.dump(cfg.freeze, {"snapshot_sha256": lib.sha256(cfg.snapshot.read_bytes()),
                          "inventory_sha256": digest, "history": [*history, digest]})
    return inventory


# ---- render ----

def fill(name: str, values: dict[str, str]) -> bytes:
    data = (SEED / name).read_text(encoding="utf-8")
    for key, value in values.items():
        data = data.replace(f"@{key}@", value)
    return data.encode()


def seed_for(cfg: lib.Config, pin: dict, row: dict) -> dict[str, bytes]:
    """The child plan of one target. Routes, CI paths and gates come from the actual base."""
    info = row["content"]
    plan = f"plans/{lib.CHILD}"
    indexes = ["plans/AGENTS.md"] if info["index_builder"] else []
    lint = lib.lint_facts(cfg.repos / row["name"], row["base_sha"])
    docker = info.get("docker") or {"dockerfiles": [], "allowlist": "", "touches": []}
    if info["workflows"]:
        preferred = [p for p in info["workflows"] if Path(p).stem in ("context", "ci", "test", "tests")]
        workflow, route = (preferred or info["workflows"])[0], "model"
    elif lint["configs"] or docker["touches"]:
        # A linter setting or a Docker image needs an edit that only an agent step makes. The agent also adds the workflow.
        workflow, route = ".github/workflows/plan-preflight.yml", "model"
    else:
        workflow, route = ".github/workflows/plan-preflight.yml", "script"
    extra = " && python3 scripts/check_context.py" if info["context_check"] else ""

    def touches(*paths: str) -> str:
        return "".join(f"  - {p}\n" for p in paths)

    scripts_index = ["scripts/AGENTS.md"] if info["index_builder"] else []
    docs_index = ["docs/README.md"] if route != "script" else []
    routed = lib.routed_layout(cfg.repos / row["name"], row["base_sha"])
    if routed["builder"]:
        # The builder lists the document in the nearest marked README. Without a marked README, nothing changes.
        docs_index = [routed["doc_index"]] if routed["doc_index"] else []
    values = {
        "WORKFLOW": workflow, "EXTRA_GATE": extra,
        "ROUTED_STEP": (f"- This repository routes its documents. `docs/plan-preflight.md` must start with front "
                        f"matter that has the line `gist: \"Read when: ...\"`. After you write it, run "
                        f"`python3 {routed['builder']}` to rebuild the index"
                        + (f" `{routed['doc_index']}`" if routed["doc_index"] else "") + ".\n")
        if routed["builder"] else "",
        "AUDIT_TOUCHES": touches(f"{plan}/records/audit.json", f"{plan}/steps/01-audit.md", *indexes),
        "INSTALL_TOUCHES": touches(lib.probe.CHECKER, lib.probe.TESTS, f"{lib.probe.FIXTURES}/**",
                                   f"{plan}/steps/02-install.md", *scripts_index, *indexes),
        "INTEGRATE_TOUCHES": touches(workflow, "docs/plan-preflight.md", *docs_index, *lint["configs"],
                                     *docker["touches"], f"{plan}/steps/03-integrate.md", *indexes),
        "LINT_STEP": ("- This repository has linter settings in " + ", ".join(f"`{c}`" for c in lint["configs"])
                      + f". Add `{lib.probe.CHECKER}` and `{lib.probe.TESTS}` to the exclude list of each linter "
                      "that reads them (for example `extend-exclude`). Never edit the two pinned files. "
                      "The gate reads the settings files.\n") if lint["configs"] else "",
        "DOCKER_STEP": ("- This repository has a Docker test image that cannot import the checker: "
                        + ", ".join(f"`{c}`" for c in docker["touches"])
                        + f". Make the image able to import `{lib.probe.CHECKER}`. Add a `COPY` line for it, or add "
                        "the file to the `.dockerignore` allowlist. Never edit the two pinned files.\n")
        if docker["touches"] else "",
        "VERIFY_TOUCHES": touches(f"{plan}/records/verify.json", f"{plan}/steps/04-verify.md", *indexes),
        # A model step has no `agent:` line: the operator selects the agent with --agent.
        "ROUTE": f"agent: script\nrun: python3 {plan}/tools/child.py integrate\n" if route == "script" else "",
    }
    files = {name: fill(name, values) for name in
             ("goal.md", "plan.md", "spec.md", "loop.yaml", "steps/01-audit.md", "steps/02-install.md",
              "steps/03-integrate.md", "steps/04-verify.md")}
    for name in ("child.py", "probe.py"):
        files[f"tools/{name}"] = (lib.FLEET / name).read_bytes()
    payload = {}
    for index, (path, entry) in enumerate(sorted(pin["files"].items())):
        stored = f"reference/{index:02d}.blob"  # a neutral name: the target does not collect it as a test
        files[stored] = lib.blob(cfg.template, entry["blob"])
        payload[path] = {"stored": stored, "sha256": entry["sha256"]}
    files["reference/target.json"] = (json.dumps(
        {"pin": pin["commit"], "base_sha": row["base_sha"], "workflow": workflow,
         "workflows": info["workflows"], "context_check": info["context_check"], "routed": routed,
         "checker_before": info["checker"], "lint": lint, "docker": docker, "payload": payload}, indent=2, sort_keys=True) + "\n").encode()
    return files


def tree_digest(files: dict[str, bytes]) -> str:
    return lib.sha256("".join(f"{p}\0{lib.sha256(files[p])}\n" for p in sorted(files)).encode())


def read_waves(bundle: Path) -> dict[str, list[list[str]]]:
    return {path.stem: [line.split("\t") for line in path.read_text(encoding="utf-8").splitlines()[1:] if line]
            for path in sorted((bundle / "waves").glob("*.tsv"))}


def write_wave(cfg: lib.Config, pin: dict, name: str, rows: list[dict]) -> None:
    record_path = cfg.bundle / "bundle.json"
    record = lib.load(record_path, "bundle record") if record_path.is_file() else {"waves": {}}
    files = {f"waves/{name}.tsv": (COLUMNS + "".join(
        f"{r['name']}\t{r['default_branch']}\t{lib.CHILD}\tseed\tseeds/{r['name']}\tyes\n" for r in rows)).encode()}
    for row in rows:
        files.update({f"seeds/{row['name']}/{p}": d for p, d in seed_for(cfg, pin, row).items()})
    digest = tree_digest(files)
    old = record["waves"].get(name)
    require(old is None or old["sha256"] == digest, f"unexpected digest change in wave {name}")
    for path, data in files.items():
        dest = cfg.bundle / path
        require(not dest.exists() or dest.read_bytes() == data, f"unexpected digest change: {path}")
        dest.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        dest.write_bytes(data)
    record["waves"][name] = {"sha256": digest, "files": sorted(files),
                             "inventory_sha256": (old or {}).get("inventory_sha256")
                             or lib.sha256(cfg.inventory.read_bytes()),
                             "pin": pin["commit"]}
    lib.dump(record_path, record)


def set_aside(cfg: lib.Config, name: str) -> None:
    """Move a wave that never ran out of the bundle. Keep its files for the record."""
    record_path = cfg.bundle / "bundle.json"
    record = lib.load(record_path, "bundle record")
    require(name in record["waves"], f"no wave {name} to replace")
    require(not (cfg.work / "fanout" / lib.PARENT / name).exists(),
            f"wave {name} has fanout state: use the fanout amend or followup commands")
    entry = record["waves"].pop(name)
    keep = cfg.root / "replaced" / entry["sha256"]
    for item in entry["files"]:
        (keep / item).parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        (cfg.bundle / item).replace(keep / item)
    lib.dump(record_path, record)


def add_to_pilot(cfg: lib.Config, pin: dict, inventory: dict, name: str) -> None:
    """Append one target to the pilot wave. The rows that already ran stay as they are."""
    record_path = cfg.bundle / "bundle.json"
    require(record_path.is_file(), "no bundle record: render the pilot wave first")
    record = lib.load(record_path, "bundle record")
    old = record["waves"].get("pilot")
    require(old, "no pilot wave: render it first")
    row = next((r for r in inventory["rows"] if r["name"] == name), None)
    require(row, f"{name}: not in the inventory")
    require(row["disposition"] == "adopt", f"{name}: not ready for adoption ({row['disposition']})")
    require(name not in {r[0] for rows in read_waves(cfg.bundle).values() for r in rows},
            f"{name}: already in a wave")
    decisions = lib.load_decisions(cfg, lib.read_snapshot(cfg.snapshot))
    decision = next((d for d in decisions if d["kind"] == "add-to-pilot" and d["repo_id"] == row["id"]), None)
    require(decision, f"{name}: no add-to-pilot decision")
    require(old["pin"] == pin["commit"], "the pin changed since the pilot wave was rendered")
    require(tree_digest({f: (cfg.bundle / f).read_bytes() for f in old["files"]}) == old["sha256"],
            "pilot wave: digest mismatch before the change")
    tsv = cfg.bundle / "waves" / "pilot.tsv"
    previous = tsv.read_bytes()
    line = f"{row['name']}\t{row['default_branch']}\t{lib.CHILD}\tseed\tseeds/{row['name']}\tyes\n".encode()
    seeds = {f"seeds/{name}/{p}": d for p, d in seed_for(cfg, pin, row).items()}
    require(not set(seeds) & set(old["files"]), f"{name}: the pilot wave already has seed files")
    for path, data in seeds.items():
        require(not (cfg.bundle / path).exists() or (cfg.bundle / path).read_bytes() == data,
                f"unexpected digest change: {path}")
    keep = cfg.root / "replaced" / old["sha256"] / "waves" / "pilot.tsv"
    keep.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    keep.write_bytes(previous)
    for path, data in seeds.items():
        dest = cfg.bundle / path
        dest.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        dest.write_bytes(data)
    tsv.write_bytes(previous + line)
    files = sorted({*old["files"], *seeds})
    record["waves"]["pilot"] = {
        "sha256": tree_digest({f: (cfg.bundle / f).read_bytes() for f in files}), "files": files,
        "inventory_sha256": lib.sha256(cfg.inventory.read_bytes()), "pin": pin["commit"],
        "added": [*old.get("added", []), {"name": name, "repo_id": row["id"], "decision": "add-to-pilot",
                                          "date": decision["date"]}],
        "history": [*old.get("history", []), {"sha256": old["sha256"], "files": old["files"],
                                              "inventory_sha256": old["inventory_sha256"]}]}
    lib.dump(record_path, record)


def render(cfg: lib.Config, kind: str, names: list[str] | None = None, size: int = 2,
           replace: bool = False, add: str | None = None) -> list[str]:
    inventory = reconcile(cfg)
    if add:
        require(kind == "pilot" and not names and not replace, "--add takes one name and only the pilot kind")
        add_to_pilot(cfg, lib.load_pin(cfg), inventory, add)
        return ["pilot"]
    if replace and kind == "pilot":
        set_aside(cfg, "pilot")
    elif replace:
        # Set aside each numbered wave that has no fanout state, then render all of them again.
        require(not names, "--replace for fleet takes no names")
        for wave in sorted(w for w in read_waves(cfg.bundle) if w.startswith("fleet-")):
            if not (cfg.work / "fanout" / lib.PARENT / wave).exists():
                set_aside(cfg, wave)
    pin = lib.load_pin(cfg)
    waves = read_waves(cfg.bundle)
    assigned = {row[0] for rows in waves.values() for row in rows}
    ready = {r["name"]: r for r in inventory["rows"] if r["disposition"] == "adopt"}
    require(size >= 1, "--size must be 1 or more")
    if kind == "pilot":
        if "pilot" in waves and not names:
            return ["pilot"]
        if not names:
            # One project from the template and one with a different layout, if both exist.
            order = sorted(ready.values(), key=lambda r: (r["visibility"] != "public", r["name"]))
            first = [next((r for r in order if r["content"]["context_check"] is layout), None)
                     for layout in (True, False)]
            picks = [r for r in first if r]
            picks += [r for r in order if r not in picks]
            names = [r["name"] for r in picks[:2]]
        require(len(names) == min(2, len(ready)) and len(set(names)) == len(names),
                "the pilot needs two distinct targets (or each ready target, if fewer)")
        require(all(n in ready for n in names), "a pilot target is not ready for adoption")
        if names:
            write_wave(cfg, pin, "pilot", [ready[n] for n in names])
        return ["pilot"] if names else []
    todo = [ready[n] for n in sorted(ready) if n not in assigned]
    number = sum(name.startswith("fleet-") for name in waves)
    made = []
    for start in range(0, len(todo), size):
        number += 1
        made.append(f"fleet-{number:02d}")
        write_wave(cfg, pin, made[-1], todo[start:start + size])
    return made


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("pin")
    rec = sub.add_parser("reconcile")
    rec.add_argument("--operator", action="store_true")
    rec.add_argument("--refreeze", action="store_true")
    ren = sub.add_parser("render")
    ren.add_argument("kind", choices=("pilot", "fleet"))
    ren.add_argument("names", nargs="*")
    ren.add_argument("--size", type=int, default=2)
    ren.add_argument("--replace", action="store_true",
                     help="replace the pilot wave, or each numbered wave, that never ran")
    ren.add_argument("--add", metavar="NAME", help="append one target to the pilot wave (needs an owner decision)")
    args = parser.parse_args(argv)
    try:
        cfg = lib.Config()
        if args.command == "pin":
            lib.dump(cfg.pin_file, make_pin(cfg))
            print("pin written")
        elif args.command == "reconcile":
            inventory = reconcile(cfg, args.operator, args.refreeze)
            counts: dict[str, int] = {}
            for row in inventory["rows"]:
                key = row["disposition"] + (f": {row['reason']}" if row["reason"] else "")
                counts[key] = counts.get(key, 0) + 1
            print(f"{len(inventory['rows'])} identities")
            for key, count in sorted(counts.items()):
                print(f"  {count:3d}  {key}")
        else:
            print("waves: " + (", ".join(render(cfg, args.kind, args.names, args.size, args.replace, args.add)) or "none"))
    except (RolloutError, OSError) as exc:
        print(f"render: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

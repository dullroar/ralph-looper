#!/usr/bin/env python3
"""Test the rollout tools with disposable Git remotes, the real driver and fake children.

Run me when: a file below plans/run-reliability/fleet changed.
It reads the pinned files from the local template clone. It uses no network and no real agent.
"""
from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

FLEET = Path(__file__).resolve().parent
sys.path.insert(0, str(FLEET))
sys.dont_write_bytecode = True
import check_rollout as check  # noqa: E402
import render  # noqa: E402
import rolloutlib as lib  # noqa: E402

REAL_TEMPLATE = lib.Config().template
FAKE_AGENT = """
import json, pathlib, subprocess
info = json.loads(pathlib.Path('plans/adopt-plan-preflight/reference/target.json').read_text())
path = pathlib.Path(info['workflow'])
path.write_text(path.read_text() + '      - run: python3 scripts/plan_preflight.py --all\\n')
doc = pathlib.Path('docs/plan-preflight.md')
doc.parent.mkdir(exist_ok=True)
doc.write_text('python3 scripts/plan_preflight.py plans/<plan>\\n')
subprocess.run(['git', 'add', str(path), str(doc)], check=True)
subprocess.run(['git', 'commit', '-qm', 'integrate'], check=True)
"""
WORKFLOW = "on: [push]\njobs:\n  a:\n    runs-on: ubuntu-latest\n    steps:\n      - run: true\n"
STEP = "---\nid: s1\nstatus: pending\ndepends_on: []\ntouches: [a]\nlane: none\ngate: true\n---\n"


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                          text=True).stdout.strip()


def commit(repo, files):
    for name, data in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode())
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "change")
    return git(repo, "rev-parse", "HEAD")


class World:
    """One owner with disposable remotes and clones."""

    def __init__(self, base: Path):
        self.base = base
        self.repos, self.remotes, self.work = base / "repos", base / "remotes" / "acme", base / "work"
        for path in (self.repos, self.remotes, self.work, base / "home"):
            path.mkdir(parents=True)
        (base / "home" / ".gitconfig").write_text(
            "[user]\n name = test\n email = test@example.invalid\n[init]\n defaultBranch = main\n")
        for key in list(os.environ):
            if key.startswith(("AGENT_CMD", "LOCAL_AGENT_CMD", "GIT_", "ROLLOUT_", "RALPH_", "MAX_")):
                del os.environ[key]
        os.environ.update(HOME=str(base / "home"), REPOS_ROOT=str(self.repos), RALPH_WORK=str(self.work),
                          PYTHONDONTWRITEBYTECODE="1", ROLLOUT_DECISIONS=str(base / "decisions.json"))
        # The template: exact copies of the pinned files.
        source = lib.files_at(REAL_TEMPLATE, lib.TEMPLATE_COMMIT, lib.probe.CHECKER, lib.probe.TESTS,
                              lib.probe.FIXTURES)
        self.files = {path: lib.blob(REAL_TEMPLATE, oid) for path, oid in source.items()}
        template = base / "template"
        template.mkdir()
        git(template, "init", "-q")
        revision = commit(template, self.files)
        os.environ.update(ROLLOUT_TEMPLATE=str(template), ROLLOUT_PIN=str(base / "pin.json"),
                          ROLLOUT_SNAPSHOT=str(base / "snapshot.json"))
        lib.dump(base / "pin.json", render.make_pin(lib.Config(), revision))
        self.rows = []

    def add(self, name, files, clone=True, remote=True, **extra):
        bare = self.remotes / f"{name}.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
        if clone:
            repo = self.repos / name
            subprocess.run(["git", "clone", "-q", str(bare), str(repo)], check=True, capture_output=True)
            commit(repo, {"README.md": f"{name}\n", **files})
            git(repo, "push", "-q", "origin", "HEAD:main")
        if not remote:
            shutil.rmtree(bare)
        self.rows.append({"id": len(self.rows) + 1, "name": name, "full_name": f"acme/{name}",
                          "visibility": "public", "default_branch": "main", "archived": False,
                          "clone_url": str(bare), **extra})

    def snapshot(self, observed="2000-01-01T00:00:00Z", path="snapshot.json"):
        lib.dump(self.base / path, {"observed_at": observed, "count": len(self.rows),
                                    "repositories": self.rows})


def build(base: Path) -> World:
    world = World(base)
    installed = {**world.files, ".github/workflows/ci.yml":
                 WORKFLOW + "      - run: python3 scripts/plan_preflight.py --all\n"}
    world.add("templated", {".github/workflows/ci.yml": WORKFLOW, "scripts/check_context.py": "pass\n"})
    world.add("plain", {"plans/TEMPLATE/steps/s1.md": STEP})  # a template folder is not a plan
    world.add("secret-project", {}, visibility="private")
    world.add("current", installed)
    world.add("divergent", {lib.probe.CHECKER: "print('local change')\n"})
    world.add("active", {"plans/other/steps/s1.md": STEP})
    world.add("gone", {}, remote=False)
    world.add("old", {}, archived=True)
    world.add("unstaged", {}, clone=False)
    subprocess.run(["git", "clone", "-q", str(world.remotes / "plain.git"), str(world.repos / "plain-alias")],
                   check=True, capture_output=True)
    world.snapshot()
    return world


def edit_inventory(cfg, change):
    """Forge the frozen inventory and its digest, to prove that the verifier recomputes."""
    data = json.loads(cfg.inventory.read_text())
    change(data["rows"])
    lib.dump(cfg.inventory, data)
    freeze = json.loads(cfg.freeze.read_text())
    freeze["inventory_sha256"] = lib.sha256(cfg.inventory.read_bytes())
    lib.dump(cfg.freeze, freeze)


class RolloutTests(unittest.TestCase):
    def setUp(self):
        saved = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(saved)))
        tmp = tempfile.TemporaryDirectory(prefix="rollout-test-")
        self.addCleanup(tmp.cleanup)
        self.world = build(Path(tmp.name).resolve())
        self.cfg = lib.Config()

    def rows(self):
        return {row["name"]: row for row in render.reconcile(self.cfg)["rows"]}

    def fails(self, pattern, function, *args):
        with self.assertRaisesRegex(lib.RolloutError, pattern):
            function(*args)

    def test_dispositions_and_inventory_gate(self):
        rows = self.rows()
        self.assertEqual(len(rows), 9)
        self.assertEqual({n for n, r in rows.items() if r["disposition"] == "adopt"},
                         {"templated", "plain", "secret-project"})
        self.assertEqual(rows["current"]["disposition"], "current")
        self.assertEqual(rows["current"]["proof"]["driver_launches"]["latent-overlap"], 0)
        self.assertEqual(rows["plain"]["aliases"], ["plain-alias"])
        for name, reason in (("divergent", "divergent"), ("active", "active plan"), ("gone", "inaccessible"),
                             ("old", "archived"), ("unstaged", "missing clone")):
            self.assertEqual(rows[name]["disposition"], "outstanding", name)
            self.assertIn(reason, rows[name]["reason"])
        self.fails("pilot wave is missing", check.check_inventory, self.cfg)
        render.render(self.cfg, "pilot", ["templated", "plain"])
        self.assertIn("9 identities", check.check_inventory(self.cfg))
        self.fails("no wave", check.check_prepared, self.cfg)
        render.render(self.cfg, "fleet")
        self.assertIn("'wave': 3", check.check_prepared(self.cfg))

        # Routes, CI paths and gates come from the base. Rendering again gives the same bytes.
        seed = self.cfg.bundle / "seeds"
        self.assertNotIn("agent:", (seed / "templated/steps/03-integrate.md").read_text())
        self.assertIn("check_context.py", (seed / "templated/steps/04-verify.md").read_text())
        self.assertIn("agent: script", (seed / "plain/steps/03-integrate.md").read_text())
        before = (self.cfg.bundle / "bundle.json").read_bytes()
        render.render(self.cfg, "pilot", ["templated", "plain"])
        self.assertEqual((self.cfg.bundle / "bundle.json").read_bytes(), before)

        wave = self.cfg.bundle / "waves/fleet-01.tsv"
        original = wave.read_bytes()
        wave.write_bytes(original + (self.cfg.bundle / "waves/pilot.tsv").read_bytes().splitlines()[1] + b"\n")
        self.fails("digest mismatch", check.check_inventory, self.cfg)
        wave.write_bytes(original)
        record = json.loads((self.cfg.bundle / "bundle.json").read_text())
        entry = record["waves"]["pilot"]
        record["waves"]["again"] = dict(entry, files=["waves/again.tsv"])
        copy = (self.cfg.bundle / "waves/pilot.tsv").read_bytes()
        (self.cfg.bundle / "waves/again.tsv").write_bytes(copy)
        record["waves"]["again"]["sha256"] = render.tree_digest({"waves/again.tsv": copy})
        lib.dump(self.cfg.bundle / "bundle.json", record)
        self.fails("duplicate assignment", check.check_inventory, self.cfg)

    def test_omissions_receipts_snapshot_and_pin(self):
        self.rows()
        render.render(self.cfg, "pilot")
        check.check_inventory(self.cfg)
        saved = self.cfg.inventory.read_bytes(), self.cfg.freeze.read_bytes()

        def restore():
            self.cfg.inventory.write_bytes(saved[0])
            self.cfg.freeze.write_bytes(saved[1])

        edit_inventory(self.cfg, lambda rows: rows.pop())
        self.fails("omitted", check.check_inventory, self.cfg)
        restore()
        edit_inventory(self.cfg, lambda rows: rows.append(rows[0]))
        self.fails("duplicate", check.check_inventory, self.cfg)
        restore()

        def claim(rows):
            row = next(r for r in rows if r["disposition"] == "adopt")
            row.update(disposition="current", proof={"commit": row["base_sha"]})
        edit_inventory(self.cfg, claim)
        self.fails("differ from the pin", check.check_inventory, self.cfg)
        restore()

        pin = json.loads(self.cfg.pin_file.read_text())
        pin["files"][lib.probe.CHECKER]["sha256"] = "0" * 64
        lib.dump(self.cfg.pin_file, pin)
        self.fails("digest mismatch", check.check_inventory, self.cfg)

        self.cfg.snapshot.write_text("")
        self.fails("missing or empty", check.frozen, self.cfg)
        lib.dump(self.cfg.snapshot, {"count": 0, "repositories": []})
        self.fails("no repositories", check.frozen, self.cfg)
        self.cfg.snapshot.unlink()
        self.fails("missing or empty", check.frozen, self.cfg)

    # ---- owner decisions ----

    def decide(self, *items, raw=None):
        ids = {row["name"]: row["id"] for row in self.world.rows}
        records = []
        for name, kind, extra in items:
            records.append({"repo_id": ids.get(name, 999), "name": name, "kind": kind, "reason": "test",
                            "decided_by": "owner", "date": "2000-01-01", **extra})
        self.cfg.decisions.parent.mkdir(parents=True, exist_ok=True)
        self.cfg.decisions.write_text(raw if raw is not None else json.dumps({"schema": 1, "decisions": records}))

    def refreeze(self):
        return {row["name"]: row for row in render.reconcile(self.cfg, refreeze=True)["rows"]}

    def test_decision_allows_an_active_plan_but_only_the_named_plans(self):
        self.rows()
        self.decide(("active", "adopt-with-active-plan", {"plans": ["other"]}))
        row = self.refreeze()["active"]
        self.assertEqual((row["disposition"], row["active_plans"], row["decision"]),
                         ("adopt", ["other"], "adopt-with-active-plan"))
        render.render(self.cfg, "pilot", ["templated", "active"])
        self.assertIn("pilot 2", check.check_inventory(self.cfg))
        # The other rules still apply, and the gate needs the decision.
        self.cfg.decisions.unlink()
        self.fails("no owner decision", check.check_inventory, self.cfg)
        self.decide(("active", "adopt-with-active-plan", {"plans": ["unrelated"]}))
        row = self.refreeze()["active"]
        self.assertEqual(row["disposition"], "outstanding")
        self.assertIn("active plan", row["reason"])
        self.decide(("divergent", "adopt-with-active-plan", {"plans": ["other"]}))
        self.assertIn("divergent", self.refreeze()["divergent"]["reason"])

    def test_a_bad_decision_record_is_an_error(self):
        self.rows()
        good = ("active", "adopt-with-active-plan", {"plans": ["other"]})
        cases = ((dict(raw="{"), "not valid JSON"), (dict(raw='{"schema": 2, "decisions": []}'), "malformed"),
                 (dict(raw='{"schema": 1, "decisions": [1]}'), "malformed"),
                 ((("active", "invent", {}),), "unknown kind"),
                 ((("unknown-repo", "add-to-pilot", {}),), "not in the snapshot"),
                 ((("active", "adopt-with-active-plan", {}),), "needs a list of plans"),
                 ((good, good), "duplicate"))
        for case, pattern in cases:
            with self.subTest(pattern=pattern):
                if isinstance(case, dict):
                    self.decide(**case)
                else:
                    self.decide(*case)
                self.fails(pattern, render.reconcile, self.cfg, False, True)
        self.cfg.decisions.unlink()
        self.assertEqual(self.refreeze()["active"]["disposition"], "outstanding")

    def test_add_to_a_pilot_that_has_fanout_state(self):
        self.decide(("secret-project", "add-to-pilot", {}), ("active", "add-to-pilot", {}),
                    ("current", "add-to-pilot", {}), ("templated", "add-to-pilot", {}))
        self.rows()
        render.render(self.cfg, "pilot", ["templated", "plain"])
        (self.cfg.work / "fanout" / lib.PARENT / "pilot").mkdir(parents=True)
        self.fails("fanout state", render.set_aside, self.cfg, "pilot")
        before = (self.cfg.bundle / "waves/pilot.tsv").read_bytes()
        old = json.loads((self.cfg.bundle / "bundle.json").read_text())["waves"]["pilot"]
        # An added target must be ready, not in a wave and named by a decision.
        for name, pattern in (("active", "not ready"), ("current", "not ready"), ("templated", "already in a wave"),
                              ("nobody", "not in the inventory")):
            self.fails(pattern, render.render, self.cfg, "pilot", None, 2, False, name)
        self.assertEqual((self.cfg.bundle / "waves/pilot.tsv").read_bytes(), before)
        self.decide(("active", "add-to-pilot", {}))
        self.fails("no add-to-pilot decision", render.render, self.cfg, "pilot", None, 2, False, "secret-project")
        self.decide(("secret-project", "add-to-pilot", {}))

        self.assertEqual(render.render(self.cfg, "pilot", add="secret-project"), ["pilot"])
        after = (self.cfg.bundle / "waves/pilot.tsv").read_bytes()
        self.assertEqual(after.splitlines()[:3], before.splitlines())
        self.assertTrue(after.splitlines()[3].startswith(b"secret-project\t"))
        entry = json.loads((self.cfg.bundle / "bundle.json").read_text())["waves"]["pilot"]
        self.assertNotEqual(entry["sha256"], old["sha256"])
        self.assertEqual(entry["history"][0]["sha256"], old["sha256"])
        self.assertEqual([a["name"] for a in entry["added"]], ["secret-project"])
        self.assertTrue((self.cfg.root / "replaced" / old["sha256"] / "waves/pilot.tsv").is_file())
        self.assertIn("pilot 3", check.check_inventory(self.cfg))
        self.fails("already in a wave", render.render, self.cfg, "pilot", None, 2, False, "secret-project")

        # Fanout sees the new row as a target to provision.
        proc = subprocess.run([sys.executable, str(lib.RUNNER_ROOT / "lib/fanout.py"), "ready", "--plan-dir",
                               str(self.cfg.bundle), "--wave", "pilot"],
                              env=dict(os.environ, RALPH_RUNNER=str(self.cfg.runner)), capture_output=True,
                              text=True, timeout=600)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("secret-project: ready seed", proc.stdout)

        # A target that no decision names fails the gate.
        self.cfg.decisions.unlink()
        self.fails("without an owner decision", check.check_inventory, self.cfg)

    def test_a_third_pilot_target_needs_a_decision(self):
        self.rows()
        render.render(self.cfg, "pilot", ["templated", "plain"])
        render.set_aside(self.cfg, "pilot")
        rows = self.rows()
        render.write_wave(self.cfg, lib.load_pin(self.cfg), "pilot",
                          [rows[n] for n in ("templated", "plain", "secret-project")])
        self.fails("limit is two", check.check_inventory, self.cfg)
        self.fails("limit is two", check.check_wave, self.cfg, "pilot")

    def test_a_conflict_fixture_that_returns_zero_fails(self):
        tree = self.world.base / "tree"
        shutil.copytree(self.world.base / "template", tree)
        (tree / lib.probe.CHECKER).write_text("print('s2 and s3, gate of s2, gate of s4')\n")
        (tree / lib.probe.TESTS).write_text(
            "import unittest\nclass T(unittest.TestCase):\n    def test_a(self):\n        pass\n")
        with self.assertRaisesRegex(lib.probe.ProbeError, "latent-overlap: expected exit 1"):
            lib.probe.cli_probes(tree)

    def test_fanout_children_publication_and_negative_receipts(self):
        self.rows()
        render.render(self.cfg, "pilot", ["templated", "plain"])
        self.fails("fanout verify failed", check.check_wave, self.cfg, "pilot")
        fake = self.world.base / "fake.py"
        fake.write_text(FAKE_AGENT)
        env = dict(os.environ, AGENT_CMD=f"{shlex.quote(sys.executable)} {shlex.quote(str(fake))}",
                   RALPH_RUNNER=str(self.cfg.runner))
        fanout = [sys.executable, str(lib.RUNNER_ROOT / "lib/fanout.py")]
        where = ["--plan-dir", str(self.cfg.bundle), "--wave", "pilot"]
        for args in (["ready"], ["run", "--agent", "claude", "--jobs", "2", "--child-env", "AGENT_CMD",
                                 "--child-env", "RALPH_RUNNER"], ["verify"]):
            proc = subprocess.run([*fanout, args[0], *where, *args[1:]], env=env, capture_output=True,
                                  text=True, timeout=600)
            logs = "".join(p.read_text()[-3000:] for p in self.cfg.work.glob("fanout/*/pilot/logs/*.out"))
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr + logs)
        self.fails("publication receipt", check.check_wave, self.cfg, "pilot")

        ids = {row["name"]: row["id"] for row in self.world.rows}
        receipts = {}
        for name, how in (("plain", "ancestry"), ("templated", "squash")):
            repo = self.world.repos / name
            head = git(repo, "rev-parse", "plan/adopt-plan-preflight")
            merge = head
            if how == "squash":
                merge = git(repo, "commit-tree", f"{head}^{{tree}}", "-p", "main", "-m", "squash")
            git(repo, "push", "-q", "origin", f"{merge}:refs/heads/main")
            receipts[name] = {
                "repo_id": ids[name], "base": "main", "child_head": head, "merge": how, "merge_sha": merge,
                "ci": {"conclusion": "success", "head_sha": head},
                "pr": {"merged": True, "repository": f"acme/{name}", "base": "main", "head_sha": head,
                       "merge_commit_sha": merge}}
            lib.dump(self.cfg.receipts / f"{ids[name]}.json", receipts[name])
        self.assertIn("2 published", check.check_wave(self.cfg, "pilot"))

        path = self.cfg.receipts / f"{ids['templated']}.json"
        for change, pattern in (({"ci": None}, "missing CI proof"), ({"child_head": "0" * 40}, "improper"),
                                ({"pr": {"merged": False}}, "contradicts")):
            lib.dump(path, {**receipts["templated"], **change})
            self.fails(pattern, check.check_wave, self.cfg, "pilot")

        # A squash merge that delivers a different checker.
        repo = self.world.repos / "templated"
        git(repo, "checkout", "-q", "-B", "other", receipts["templated"]["merge_sha"])
        changed = commit(repo, {lib.probe.CHECKER: self.world.files[lib.probe.CHECKER] + b"# changed\n"})
        git(repo, "push", "-q", "origin", f"{changed}:refs/heads/main")
        git(repo, "checkout", "-q", "main")
        lib.dump(path, receipts["templated"])
        self.fails("differ from the pin", check.check_wave, self.cfg, "pilot")

        self.world.snapshot("2000-01-02T00:00:00Z", "owner-inventory-final.json")
        self.fails("outstanding", check.check_coverage, self.cfg)


class LintLessonTests(unittest.TestCase):
    """Pilot finding: the target lint rejects the vendored files, so the child must exclude them."""

    def test_lint_settings_commands_and_seed(self):
        saved = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(saved)))
        tmp = tempfile.TemporaryDirectory(prefix="rollout-lint-")
        self.addCleanup(tmp.cleanup)
        world = World(Path(tmp.name).resolve())
        lint_flow = (WORKFLOW + "      - run: ruff check .\n      - run: |\n          ruff format --check .\n"
                     "      - run: pip install ruff black\n      - run: ruff check . | tee out\n")
        world.add("linted", {".github/workflows/test.yml": lint_flow,
                             "pyproject.toml": "[tool.ruff]\nextend-exclude = []\n"})
        world.add("settings-only", {"pyproject.toml": "[tool.black]\nline-length = 100\n"})
        world.add("unrelated", {"pyproject.toml": "[tool.setuptools]\nname = 'x'\n"})
        world.snapshot()
        cfg = lib.Config()
        rows = {row["name"]: row for row in render.reconcile(cfg)["rows"]}
        facts = {name: lib.lint_facts(cfg.repos / name, row["base_sha"]) for name, row in rows.items()}
        self.assertEqual(facts["linted"], {"configs": ["pyproject.toml"], "tools": ["ruff"],
                                           "commands": ["ruff check .", "ruff format --check ."]})
        self.assertEqual(facts["settings-only"], {"configs": ["pyproject.toml"], "tools": ["black"], "commands": []})
        self.assertEqual(facts["unrelated"], {"configs": [], "tools": [], "commands": []})

        linted = render.seed_for(cfg, lib.load_pin(cfg), rows["linted"])
        step = linted["steps/03-integrate.md"].decode()
        self.assertIn("  - pyproject.toml\n", step)
        self.assertIn("extend-exclude", step)
        self.assertIn("persist-credentials: false", step)
        self.assertEqual(json.loads(linted["reference/target.json"])["lint"]["commands"],
                         ["ruff check .", "ruff format --check ."])
        # A target with only a settings file has no CI file to edit, so an agent step makes the change.
        settings = render.seed_for(cfg, lib.load_pin(cfg), rows["settings-only"])
        self.assertNotIn("agent: script", settings["steps/03-integrate.md"].decode())
        plain = render.seed_for(cfg, lib.load_pin(cfg), rows["unrelated"])
        self.assertIn("agent: script", plain["steps/03-integrate.md"].decode())
        self.assertNotIn("linter settings", plain["steps/03-integrate.md"].decode())

        # A recipe change replaces the numbered waves that never ran, and keeps the pilot.
        render.render(cfg, "pilot", ["linted", "settings-only"])
        self.assertEqual(render.render(cfg, "fleet"), ["fleet-01"])
        before = json.loads((cfg.bundle / "bundle.json").read_text())["waves"]
        self.assertEqual(render.render(cfg, "fleet", replace=True), ["fleet-01"])
        after = json.loads((cfg.bundle / "bundle.json").read_text())["waves"]
        self.assertEqual(after["pilot"], before["pilot"])
        self.assertTrue((cfg.root / "replaced" / before["fleet-01"]["sha256"]).is_dir())


ROUTED_BUILDER = '''
import sys
from pathlib import Path
BEGIN, END = "<!-- BEGIN GENERATED CONTEXT INDEX -->", "<!-- END GENERATED CONTEXT INDEX -->"
check = "--check" in sys.argv
root = Path.cwd()
bad = stale = False
for readme in sorted(root.rglob("README.md")):
    text = readme.read_text()
    if BEGIN not in text:
        continue
    head, rest = text.split(BEGIN, 1)
    tail = rest.split(END, 1)[1]
    lines = []
    for path in sorted(readme.parent.rglob("*.md")):
        if path.name == "README.md":
            continue
        body = path.read_text()
        gist = [l[5:].strip().strip('"') for l in body.split("---")[1].splitlines() if l.startswith("gist:")] \\
            if body.startswith("---\\n") else []
        if not gist:
            print(f"ERROR {path}: missing gist front matter")
            bad = True
            continue
        rel = path.relative_to(readme.parent).as_posix()
        lines.append(f"* [{rel}](./{rel}).\\n  {gist[0]}")
    new = f"{head}{BEGIN}\\n\\n" + "\\n".join(lines) + f"\\n\\n{END}{tail}"
    if new != text:
        stale = True
        if not check:
            readme.write_text(new)
sys.exit(1 if bad or (check and stale) else 0)
'''
ROUTED_CHECK = "import subprocess, sys\nsys.exit(subprocess.run([sys.executable, 'scripts/build_context_indexes.py', '--check']).returncode)\n"


class RoutedDocsTests(unittest.TestCase):
    """Fleet finding: a target that routes its documents needs front matter and a rebuilt index."""

    def test_routed_layout_old_seed_fails_and_new_seed_passes(self):
        saved = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(saved)))
        tmp = tempfile.TemporaryDirectory(prefix="rollout-routed-")
        self.addCleanup(tmp.cleanup)
        world = World(Path(tmp.name).resolve())
        marked = "# Docs\n\n<!-- BEGIN GENERATED CONTEXT INDEX -->\n\n<!-- END GENERATED CONTEXT INDEX -->\n"
        world.add("routed", {"scripts/build_context_indexes.py": ROUTED_BUILDER,
                             "scripts/check_context.py": ROUTED_CHECK, "docs/README.md": marked})
        world.add("template-layout", {"scripts/check_context.py": "pass\n"})
        world.snapshot()
        cfg = lib.Config()
        rows = {row["name"]: row for row in render.reconcile(cfg)["rows"]}
        repo = cfg.repos / "routed"
        facts = lib.routed_layout(repo, rows["routed"]["base_sha"])
        self.assertEqual(facts, {"builder": "scripts/build_context_indexes.py", "indexes": ["docs/README.md"],
                                 "doc_index": "docs/README.md"})
        self.assertEqual(lib.routed_layout(cfg.repos / "template-layout", rows["template-layout"]["base_sha"]),
                         {"builder": "", "indexes": [], "doc_index": ""})

        seed = render.seed_for(cfg, lib.load_pin(cfg), rows["routed"])
        step = seed["steps/03-integrate.md"].decode()
        self.assertIn("agent: script", step)
        self.assertIn("  - docs/README.md\n", step)
        self.assertEqual(json.loads(seed["reference/target.json"])["routed"], facts)
        other = render.seed_for(cfg, lib.load_pin(cfg), rows["template-layout"])
        self.assertNotIn("  - docs/README.md\n", other["steps/03-integrate.md"].decode())
        self.assertNotIn("routes its documents", other["steps/03-integrate.md"].decode())

        def run(*args):
            return subprocess.run([sys.executable, *args], cwd=repo, capture_output=True, text=True)

        child = str(FLEET / "child.py")
        for name, data in seed.items():
            if name == "reference/target.json":
                path = repo / "plans" / lib.CHILD / name
                path.parent.mkdir(parents=True)
                path.write_bytes(data)
        # The new seed writes the front matter and rebuilds the index.
        proc = run(child, "integrate")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        # The old seed: a document with no front matter fails the check of the target.
        (repo / "docs/plan-preflight.md").write_text(
            "# Plan preflight\n\npython3 scripts/plan_preflight.py plans/<plan>\n")
        self.assertNotEqual(run("scripts/check_context.py").returncode, 0)
        self.assertIn("front matter", run(child, "check-integrate").stderr)
        proc = run(child, "integrate")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(run("scripts/check_context.py").returncode, 0)
        self.assertIn("plan-preflight.md", (repo / "docs/README.md").read_text())
        self.assertTrue((repo / "docs/plan-preflight.md").read_text().startswith('---\ngist: "Read when: '))
        # The gate of the step needs the CI workflow too, so only the doc part runs here.
        done = run(child, "check-integrate")
        self.assertNotIn("front matter", done.stderr)
        # A stale index or a wrong gist form fails the check.
        (repo / "docs/plan-preflight.md").write_text(
            '---\ngist: "Plan preflight"\n---\n\npython3 scripts/plan_preflight.py plans/<plan>\n')
        self.assertIn("front matter", run(child, "check-integrate").stderr)


SCHEDULED = """name: readme
on:
  schedule:
    - cron: "0 3 * * 1"
  workflow_dispatch:
permissions:
  contents: write
jobs:
  update:
    runs-on: ubuntu-latest
    steps:
      - run: echo update
"""
DOCKERFILE = "FROM python:3.12-slim\nWORKDIR /app\nCOPY tests ./tests\nCOPY scripts/other.py ./scripts/other.py\n"
ALLOWLIST = "*\n!tests\n!scripts/other.py\n"


class CiTriggerTests(unittest.TestCase):
    """Fleet findings: a scheduled write workflow is no CI, and a Docker test image can miss the checker."""

    def test_workflow_qualification(self):
        qualifies = child_module().workflow_qualifies
        self.assertTrue(qualifies(WORKFLOW))
        self.assertTrue(qualifies("on: pull_request\njobs: {}\n"))
        self.assertTrue(qualifies("on:\n  pull_request:\n    branches: [main]\npermissions:\n  contents: read\n"))
        self.assertTrue(qualifies("on: [push, pull_request]\n"))
        self.assertFalse(qualifies(SCHEDULED))
        self.assertFalse(qualifies("on: [pull_request]\npermissions:\n  contents: write\n"))
        self.assertFalse(qualifies("on: pull_request\njobs:\n  a:\n    permissions: write-all\n"))
        self.assertFalse(qualifies("on:\n  push:\n    branches: [main]\n"))
        self.assertFalse(qualifies("on:\n  pull_request:\n    paths: ['docs/**']\n"))

    def test_scheduled_only_target_gets_the_new_workflow_and_the_old_check_fails(self):
        saved = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(saved)))
        tmp = tempfile.TemporaryDirectory(prefix="rollout-ci-")
        self.addCleanup(tmp.cleanup)
        world = World(Path(tmp.name).resolve())
        world.add("cron-only", {".github/workflows/readme.yml": SCHEDULED})
        world.snapshot()
        cfg = lib.Config()
        row = {r["name"]: r for r in render.reconcile(cfg)["rows"]}["cron-only"]
        info = row["content"]
        self.assertEqual((info["workflows"], info["other_workflows"], info["ci"]),
                         ([], [".github/workflows/readme.yml"], False))
        seed = render.seed_for(cfg, lib.load_pin(cfg), row)
        target = json.loads(seed["reference/target.json"])
        self.assertEqual(target["workflow"], ".github/workflows/plan-preflight.yml")
        self.assertIn("agent: script", seed["steps/03-integrate.md"].decode())
        self.assertNotIn("readme.yml", seed["steps/03-integrate.md"].decode())

        repo = cfg.repos / "cron-only"
        (repo / "plans" / lib.CHILD / "reference").mkdir(parents=True)
        (repo / "plans" / lib.CHILD / "reference/target.json").write_bytes(seed["reference/target.json"])

        def run(*args):
            return subprocess.run([sys.executable, str(FLEET / "child.py"), *args], cwd=repo,
                                  capture_output=True, text=True)

        self.assertEqual(run("integrate").returncode, 0)
        self.assertEqual(run("check-integrate").returncode, 0)
        # The old failure: the agent added the command to the scheduled job and left the new file out.
        new = repo / ".github/workflows/plan-preflight.yml"
        new.unlink()
        old = repo / ".github/workflows/readme.yml"
        old.write_text(SCHEDULED + "      - run: python3 scripts/plan_preflight.py --all\n")
        target["workflow"] = ".github/workflows/readme.yml"
        (repo / "plans" / lib.CHILD / "reference/target.json").write_text(json.dumps(target))
        self.assertIn("does not run on pull requests", run("check-integrate").stderr)

    def test_docker_image_facts(self):
        saved = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(saved)))
        tmp = tempfile.TemporaryDirectory(prefix="rollout-docker-")
        self.addCleanup(tmp.cleanup)
        world = World(Path(tmp.name).resolve())
        world.add("image", {"docker/Dockerfile.test": DOCKERFILE, ".dockerignore": ALLOWLIST})
        world.add("whole-scripts", {"Dockerfile": DOCKERFILE + "COPY scripts ./scripts\n"})
        world.add("no-docker", {})
        world.snapshot()
        cfg = lib.Config()
        facts = {n: lib.docker_facts(cfg.repos / n, "HEAD") for n in ("image", "whole-scripts", "no-docker")}
        self.assertEqual(facts["image"], {"dockerfiles": ["docker/Dockerfile.test"], "allowlist": ".dockerignore",
                                          "touches": [".dockerignore", "docker/Dockerfile.test"]})
        self.assertEqual(facts["whole-scripts"]["dockerfiles"], [])
        self.assertEqual(facts["no-docker"], {"dockerfiles": [], "allowlist": "", "touches": []})
        rows = {r["name"]: r for r in render.reconcile(cfg)["rows"]}
        self.assertEqual(rows["image"]["content"]["docker"], facts["image"])
        pin = lib.load_pin(cfg)
        seed = render.seed_for(cfg, pin, rows["image"])
        text = seed["steps/03-integrate.md"].decode()
        self.assertIn("  - docker/Dockerfile.test\n", text)
        self.assertIn("  - .dockerignore\n", text)
        self.assertIn("Docker test image", text)
        self.assertNotIn("agent: script", text)  # no workflow and a Docker fact: the agent step
        self.assertEqual(json.loads(seed["reference/target.json"])["docker"], facts["image"])
        plain = render.seed_for(cfg, pin, rows["no-docker"])["steps/03-integrate.md"].decode()
        self.assertNotIn("Docker test image", plain)
        self.assertIn("agent: script", plain)


class ExclusionTests(unittest.TestCase):
    """Owner decision: an archived repository can be excluded on the record. The denominator stays."""

    def setUp(self):
        saved = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(saved)))
        tmp = tempfile.TemporaryDirectory(prefix="rollout-exclude-")
        self.addCleanup(tmp.cleanup)
        self.world = World(Path(tmp.name).resolve())
        self.world.add("current", {**self.world.files, ".github/workflows/ci.yml":
                                   WORKFLOW + "      - run: python3 scripts/plan_preflight.py --all\n"})
        self.world.add("old", {}, archived=True)
        self.world.add("older", {}, archived=True)
        self.world.snapshot()
        self.cfg = lib.Config()

    def decide(self, *names, kind="exclude"):
        ids = {row["name"]: row["id"] for row in self.world.rows}
        records = [{"repo_id": ids[n], "name": n, "kind": kind, "reason": f"archived: {n}",
                    "decided_by": "owner", "date": "2000-01-01"} for n in names]
        self.cfg.decisions.parent.mkdir(parents=True, exist_ok=True)
        self.cfg.decisions.write_text(json.dumps({"schema": 1, "decisions": records}))

    def freeze(self):
        return {r["name"]: r for r in render.reconcile(self.cfg, refreeze=True)["rows"]}

    def final(self, observed="2000-01-02T00:00:00Z"):
        self.world.snapshot(observed, "owner-inventory-final.json")

    def fails(self, pattern, function, *args):
        with self.assertRaisesRegex(lib.RolloutError, pattern):
            function(*args)

    def test_label_wording(self):
        self.assertEqual(lib.coverage_label(5, 0), "full fleet coverage")
        self.assertEqual(lib.coverage_label(5, 2),
                         "coverage: complete for 3 of 5 repositories; 2 excluded by owner decision")

    def test_excluded_archived_row_passes_and_is_counted_apart(self):
        rows = self.freeze()
        self.assertEqual((rows["old"]["disposition"], rows["old"]["reason"]), ("outstanding", "archived"))
        self.decide("old", "older")
        rows = self.freeze()
        for name in ("old", "older"):
            self.assertEqual((rows[name]["disposition"], rows[name]["reason"], rows[name]["decision"]),
                             ("excluded", f"archived: {name}", "exclude"))
        self.assertEqual(len(rows), 3)  # the denominator does not change
        self.assertIn("current 1, adopt 0, excluded 2, outstanding 0", check.check_inventory(self.cfg))
        self.assertIn("'excluded': 2", check.check_prepared(self.cfg))
        self.final()
        out = check.check_coverage(self.cfg)
        self.assertIn("current 1 (newly adopted 0, already current 1), excluded 2, outstanding 0", out)
        self.assertTrue(out.endswith("coverage: complete for 1 of 3 repositories; 2 excluded by owner decision"))
        self.assertNotIn("full fleet coverage", out)
        # One exclusion is not enough: the other archived row stays outstanding.
        self.decide("old")
        self.freeze()
        self.fails("outstanding .*\n.*older: outstanding \\(archived\\)", check.check_coverage, self.cfg)
        # The gate needs the decision.
        self.decide("old", "older")
        self.freeze()
        self.cfg.decisions.unlink()
        self.fails("excluded without a valid owner decision", check.check_inventory, self.cfg)

    def test_full_fleet_coverage_without_exclusions(self):
        self.world.rows = [r for r in self.world.rows if r["name"] == "current"]
        self.world.snapshot()
        self.freeze()
        self.final()
        out = check.check_coverage(self.cfg)
        self.assertTrue(out.endswith("\nfull fleet coverage"), out)
        self.assertNotIn("excluded by owner decision", out)

    def test_exclusion_of_a_row_that_is_not_archived_is_an_error(self):
        self.decide("current")
        self.fails("not archived", render.reconcile, self.cfg, False, True)
        self.decide("old", kind="add-to-pilot")  # other kinds keep their rules
        self.assertEqual(self.freeze()["old"]["disposition"], "outstanding")

    def test_a_row_that_becomes_unarchived_is_classified_again(self):
        self.decide("old")
        self.assertEqual(self.freeze()["old"]["disposition"], "excluded")
        next(r for r in self.world.rows if r["name"] == "old")["archived"] = False
        self.world.snapshot()
        row = self.freeze()["old"]
        self.assertNotEqual(row["disposition"], "excluded")
        self.assertEqual(row["decision"], "")
        # Only the earlier freeze allows this. A new freeze from scratch rejects the stale decision.
        shutil.rmtree(self.cfg.root)
        self.fails("not archived", render.reconcile, self.cfg, False, True)

    def test_coverage_rejects_a_row_that_was_unarchived_after_the_freeze(self):
        self.decide("old", "older")
        self.freeze()
        next(r for r in self.world.rows if r["name"] == "old")["archived"] = False
        self.final()
        self.fails("old: outstanding \\(no longer archived", check.check_coverage, self.cfg)


def child_module():
    import child
    return child


if __name__ == "__main__":
    unittest.main()

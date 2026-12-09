"""Shared paths, Git access and inspection of a target at one commit. Standard library only."""
from __future__ import annotations

import fcntl
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
from contextlib import contextmanager
from pathlib import Path

FLEET = Path(__file__).resolve().parent
# The runner root holds lib/pick_step.py. Search upward, so the tools also work from plans/archive/.
RUNNER_ROOT = next(p for p in FLEET.parents if (p / "lib" / "pick_step.py").is_file())
sys.path.insert(0, str(FLEET))
sys.path.insert(0, str(RUNNER_ROOT / "lib"))
import child  # noqa: E402
import probe  # noqa: E402
from pick_step import parse as front_matter  # noqa: E402

TEMPLATE_COMMIT = "11adb408ed5b43cc79aca476c6a4cdb1eac663c9"
CHECKER_BLOB = "f2c2fb7b840ceb1cc3473712e821b760d21a9c3d"
CHILD = "adopt-plan-preflight"
PARENT = "run-reliability"


class RolloutError(RuntimeError):
    pass


def require(condition, message: str) -> None:
    if not condition:
        raise RolloutError(message)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load(path: Path, label: str):
    require(path.is_file() and path.stat().st_size, f"{label} is missing or empty: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise RolloutError(f"{label} is not valid JSON: {exc}") from exc


def dump(path: Path, data) -> None:
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    draft = path.with_name(path.name + ".tmp")
    draft.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(draft, path)


def git(repo: Path, *args: str, env: dict | None = None, ok: bool = False) -> bytes | None:
    base = {k: v for k, v in (env or os.environ).items()
            if not k.startswith("GIT_") or k.startswith(("GIT_AUTHOR", "GIT_COMMITTER", "GIT_CONFIG"))}
    base.update(GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
    proc = subprocess.run(["git", "-C", str(repo), *args], env=base, capture_output=True,
                          timeout=180, check=False)
    if proc.returncode != 0:
        if ok:
            return None
        raise RolloutError(f"{repo.name}: git {args[0]} failed: {proc.stderr.decode(errors='replace').strip()}")
    return proc.stdout


def text(repo: Path, *args: str) -> str:
    out = git(repo, *args, ok=True)
    return out.decode("utf-8", "replace").strip() if out is not None else ""


def commit_of(repo: Path, name: str) -> str:
    return text(repo, "rev-parse", "--verify", "--quiet", f"{name}^{{commit}}")


def is_ancestor(repo: Path, old: str, new: str) -> bool:
    return git(repo, "merge-base", "--is-ancestor", old, new, ok=True) is not None


def files_at(repo: Path, commit: str, *paths: str) -> dict[str, str]:
    """Map of path -> blob id below the paths in one commit."""
    result = {}
    for line in text(repo, "ls-tree", "-r", commit, "--", *paths).splitlines():
        meta, path = line.split("\t", 1)
        result[path] = meta.split()[2]
    return result


def blob(repo: Path, oid_or_spec: str) -> bytes:
    return git(repo, "cat-file", "blob", oid_or_spec)


class Config:
    """All locations. Tests set the environment variables to disposable directories."""

    def __init__(self):
        env = os.environ
        common = text(RUNNER_ROOT, "rev-parse", "--path-format=absolute", "--git-common-dir")
        default_root = Path(common).parent.parent if common else RUNNER_ROOT.parent
        self.repos = Path(env.get("REPOS_ROOT") or default_root).resolve()
        self.work = Path(env.get("RALPH_WORK") or Path.home() / "repo-work").resolve()
        runtime = self.work / "ralph-looper" / PARENT
        self.snapshot = Path(env.get("ROLLOUT_SNAPSHOT") or runtime / "operator" / "owner-inventory.json")
        self.final_snapshot = Path(env.get("ROLLOUT_FINAL_SNAPSHOT")
                                   or self.snapshot.with_name("owner-inventory-final.json"))
        self.root = Path(env.get("ROLLOUT_ROOT") or runtime / "rollout").resolve()
        self.registry = Path(env.get("ROLLOUT_REGISTRY") or self.repos / "repos.md")
        self.runner = Path(env.get("RALPH_RUNNER") or RUNNER_ROOT / "ralph-looper").resolve()
        self.pin_file = Path(env.get("ROLLOUT_PIN") or FLEET / "pin.json")
        self.template = Path(env.get("ROLLOUT_TEMPLATE") or self.repos / "repo-template")
        self.decisions = Path(env.get("ROLLOUT_DECISIONS") or runtime / "operator" / "owner-decisions.json")
        self.inventory = self.root / "inventory.json"
        self.freeze = self.root / "freeze.json"
        self.bundle = self.root / PARENT  # fanout uses the last component in its state key
        self.receipts = self.root / "receipts"


def read_snapshot(path: Path) -> dict:
    data = load(path, "owner snapshot")
    repos = data.get("repositories")
    require(isinstance(repos, list) and repos, "owner snapshot has no repositories")
    require(data.get("count") == len(repos), "owner snapshot count differs from its repository list")
    for key in ("id", "name"):
        require(len({r.get(key) for r in repos}) == len(repos), f"owner snapshot has a duplicate {key}")
    for repo in repos:
        require(all(repo.get(k) not in (None, "") for k in
                    ("id", "name", "full_name", "visibility", "default_branch", "clone_url"))
                and "archived" in repo, f"owner snapshot row is incomplete: {repo.get('name')}")
    return data


DECISION_KINDS = ("adopt-with-active-plan", "add-to-pilot", "exclude")


def coverage_label(total: int, excluded: int) -> str:
    """The fixed wording of a passing coverage result. A record copies it."""
    if not excluded:
        return "full fleet coverage"
    return (f"coverage: complete for {total - excluded} of {total} repositories; "
            f"{excluded} excluded by owner decision")


def exclusion_of(decisions: list[dict], repo_id: int) -> dict | None:
    """The exclude decision of one repository, if any."""
    return next((d for d in decisions if d["kind"] == "exclude" and d["repo_id"] == repo_id), None)


def load_decisions(cfg: Config, snapshot: dict) -> list[dict]:
    """Read the owner decision record. A missing file means no decisions. Anything else wrong is an error."""
    if not cfg.decisions.exists():
        return []
    data = load(cfg.decisions, "owner decision record")
    require(isinstance(data, dict) and data.get("schema") == 1 and isinstance(data.get("decisions"), list),
            "owner decision record is malformed: expected schema 1 and a decisions list")
    names = {r["id"]: r["name"] for r in snapshot["repositories"]}
    seen = set()
    for item in data["decisions"]:
        require(isinstance(item, dict), "owner decision record is malformed: a decision is not an object")
        kind = item.get("kind")
        require(kind in DECISION_KINDS, f"owner decision record has an unknown kind: {kind!r}")
        repo_id = item.get("repo_id")
        require(isinstance(repo_id, int) and not isinstance(repo_id, bool) and repo_id in names,
                f"owner decision record names a repository that is not in the snapshot: {repo_id!r}")
        require(item.get("name") == names[repo_id], f"owner decision record: the name differs from the snapshot (id {repo_id})")
        for key in ("reason", "decided_by", "date"):
            require(isinstance(item.get(key), str) and item[key], f"owner decision record: missing {key} (id {repo_id})")
        require(item["decided_by"] == "owner", f"owner decision record: not decided by the owner (id {repo_id})")
        if kind == "adopt-with-active-plan":
            plans = item.get("plans")
            require(isinstance(plans, list) and plans and all(isinstance(p, str) and p for p in plans),
                    f"owner decision record: {kind} needs a list of plans (id {repo_id})")
        require((repo_id, kind) not in seen, f"owner decision record: duplicate {kind} for id {repo_id}")
        seen.add((repo_id, kind))
    return data["decisions"]


def identity_of(url: str) -> str:
    """owner/name of a remote URL, in lower case."""
    parts = url.strip().rstrip("/").removesuffix(".git").replace(":", "/").split("/")
    return "/".join(parts[-2:]).lower()


def remote_head(url: str, branch: str, operator: bool, cwd: Path) -> str:
    """Read the head of a remote branch. Without `operator`, use no credential and no user config."""
    env = dict(os.environ)
    args = ["ls-remote", url, f"refs/heads/{branch}"]
    if not operator:
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ASKPASS="false",
                   SSH_ASKPASS="false")
        args = ["-c", "credential.helper=", *args]
    try:
        out = git(cwd, *args, env=env, ok=True)
    except subprocess.TimeoutExpired:
        return ""
    return out.decode().split()[0] if out else ""


def load_pin(cfg: Config) -> dict:
    """Read the pin. Compare it with the fixed template revision and, if present, the Git objects."""
    pin = load(cfg.pin_file, "source pin")
    require(pin.get("commit") and pin.get("files"), "source pin is incomplete")
    if not os.environ.get("ROLLOUT_PIN"):
        require(pin["commit"] == TEMPLATE_COMMIT and pin["files"][probe.CHECKER]["blob"] == CHECKER_BLOB,
                "source pin differs from the approved template revision")
    require(cfg.template.is_dir() and commit_of(cfg.template, pin["commit"]),
            "the pinned template commit is not available")
    actual = files_at(cfg.template, pin["commit"], probe.CHECKER, probe.TESTS, probe.FIXTURES)
    require(set(actual) == set(pin["files"]), "digest mismatch: the set of pinned files differs")
    for path, entry in pin["files"].items():
        require(actual[path] == entry["blob"] and sha256(blob(cfg.template, entry["blob"])) == entry["sha256"],
                f"digest mismatch: {path}")
    return pin


def delivered(repo: Path, commit: str, pin: dict) -> dict:
    """Describe the checker, its tests and the CI entry points at one commit of a target."""
    found = files_at(repo, commit, probe.CHECKER, probe.TESTS, probe.FIXTURES)
    wanted = {path: entry["blob"] for path, entry in pin["files"].items()}
    if probe.CHECKER not in found:
        state = "absent"
    elif found[probe.CHECKER] != wanted[probe.CHECKER]:
        state = "divergent"
    else:
        state = "complete" if found == wanted else "partial"
    workflows = {path: blob(repo, oid).decode("utf-8", "replace")
                 for path, oid in files_at(repo, commit, ".github/workflows").items()
                 if path.endswith((".yml", ".yaml"))}
    scripts = files_at(repo, commit, "scripts")
    # `workflows` lists only the workflows that can hold the checker: they run on pull requests and
    # need no write permission. A scheduled job that rewrites files does not qualify (fleet finding).
    usable = {path: text for path, text in workflows.items() if child.workflow_qualifies(text)}
    return {"checker": found.get(probe.CHECKER), "state": state, "workflows": sorted(usable),
            "other_workflows": sorted(set(workflows) - set(usable)),
            "ci": probe.ci_invokes(list(usable.values())),
            "context_check": "scripts/check_context.py" in scripts,
            "index_builder": "scripts/build_indexes.py" in scripts,
            "docker": docker_facts(repo, commit)}


COPY_LINE = re.compile(r"^\s*COPY\s+(?:--\S+\s+)*(.+?)\s*$", re.I)


def docker_facts(repo: Path, commit: str) -> dict:
    """Docker images that copy `tests` but cannot import `scripts/plan_preflight.py` (fleet finding).

    `dockerfiles`: Dockerfiles that copy `tests` and not all of `scripts` (and no `COPY .`).
    `allowlist`: the `.dockerignore` (empty if none) that starts with `*` and does not let the checker through.
    `touches`: the files that step 03 must be able to change. No Docker run happens here.
    """
    files = files_at(repo, commit)
    needing = []
    for path, oid in sorted(files.items()):
        name = Path(path).name
        if not (name.startswith("Dockerfile") or name.endswith(".Dockerfile")):
            continue
        sources = []
        for line in blob(repo, oid).decode("utf-8", "replace").splitlines():
            match = COPY_LINE.match(line.split("#")[0])
            if match:
                sources += [s.strip("./") if s.strip("./") else "." for s in match.group(1).split()[:-1]]
        copies_all = any(s in (".", "scripts") for s in sources)
        if any(s == "tests" or s.startswith("tests/") for s in sources) and not copies_all \
                and probe.CHECKER not in sources:
            needing.append(path)
    allowlist = ""
    ignore = files.get(".dockerignore")
    if ignore:
        rules = [r.strip() for r in blob(repo, ignore).decode("utf-8", "replace").splitlines()
                 if r.strip() and not r.strip().startswith("#")]
        if rules and rules[0] == "*":
            opened = {r[1:].strip("/") for r in rules if r.startswith("!")}
            if not opened & {"scripts", "scripts/**", probe.CHECKER, "**"}:
                allowlist = ".dockerignore"
    return {"dockerfiles": needing, "allowlist": allowlist,
            "touches": sorted(needing + ([allowlist] if allowlist else []))}


ROUTED_BUILDER = "scripts/build_context_indexes.py"
ROUTED_MARKER = "<!-- BEGIN GENERATED CONTEXT INDEX -->"
ROUTED_SKIP = {".git", ".venv", "node_modules", "build", "dist", "__pycache__", ".hypothesis"}


def routed_layout(repo: Path, commit: str) -> dict:
    """The routed-docs layout: a builder that reads `gist: "Read when: ..."` and writes the README indexes.

    `indexes` are all README files with the marker. `doc_index` is the one that lists docs/plan-preflight.md:
    the nearest README above it that has the marker (empty if none).
    """
    if ROUTED_BUILDER not in files_at(repo, commit, "scripts"):
        return {"builder": "", "indexes": [], "doc_index": ""}
    indexes = []
    for path, oid in files_at(repo, commit).items():
        if Path(path).name == "README.md" and not ROUTED_SKIP & set(Path(path).parts) \
                and ROUTED_MARKER in blob(repo, oid).decode("utf-8", "replace"):
            indexes.append(path)
    indexes.sort()
    doc_index = next((p for p in ("docs/README.md", "README.md") if p in indexes), "")
    return {"builder": ROUTED_BUILDER, "indexes": indexes, "doc_index": doc_index}


LINT_CONFIGS = {  # file -> text that shows a linter setting (None: the file name is enough)
    "ruff.toml": None, ".ruff.toml": None, ".flake8": None,
    "pyproject.toml": re.compile(r"^\[tool\.(ruff|black|isort|flake8)\b", re.M),
    "setup.cfg": re.compile(r"^\[(flake8)\]", re.M), "tox.ini": re.compile(r"^\[(flake8)\]", re.M),
}
LINT_COMMAND = re.compile(r"^(?:-\s*)?(?:run:\s*)?((?:uv run |python3? -m )?(?:ruff (?:check|format)|flake8|black|isort)\b[^|;&<>$`]*)$")


def lint_facts(repo: Path, commit: str) -> dict:
    """Linter settings and the CI lint commands at one commit. The child excludes the vendored files from them."""
    found = files_at(repo, commit, *LINT_CONFIGS)
    configs, tools = [], set()
    for path, oid in sorted(found.items()):
        pattern = LINT_CONFIGS[path]
        if pattern is None:
            names = {Path(path).stem.lstrip(".")}
        else:
            names = {m.group(1) for m in pattern.finditer(blob(repo, oid).decode("utf-8", "replace"))}
        if names:
            configs.append(path)
            tools |= names
    commands = []
    for path, oid in sorted(files_at(repo, commit, ".github/workflows").items()):
        if path.endswith((".yml", ".yaml")):
            for line in blob(repo, oid).decode("utf-8", "replace").splitlines():
                match = LINT_COMMAND.match(line.split("#")[0].strip())
                if match and match.group(1).strip() not in commands:
                    commands.append(match.group(1).strip())
    # `tools` names the linters that the settings files configure. CI can hide its lint command in a
    # wrapper script, so the child also lints the two vendored files directly.
    return {"configs": configs, "commands": commands, "tools": sorted(tools)}


@contextmanager
def checkout(repo: Path, commit: str):
    """A clean scratch copy of one commit."""
    with tempfile.TemporaryDirectory(prefix="rollout-tree-") as tmp:
        tree = Path(tmp).resolve() / repo.name
        tree.mkdir()
        with tarfile.open(fileobj=io.BytesIO(git(repo, "archive", "--format=tar", commit))) as tar:
            tar.extractall(tree, filter="data")
        yield tree


def prove(repo: Path, commit: str, pin: dict, runner: Path) -> dict:
    """The full proof of an installed checker at one commit. Raise if any part fails."""
    info = delivered(repo, commit, pin)
    require(info["state"] == "complete", f"{repo.name}: delivered checker files differ from the pin ({info['state']})")
    require(info["ci"], f"{repo.name}: missing CI proof: no workflow runs the checker")
    try:
        with checkout(repo, commit) as tree:
            return {"commit": commit, "pin": pin["commit"], "cli": probe.cli_probes(tree),
                    "driver_launches": probe.driver_probes(tree, runner)}
    except probe.ProbeError as exc:
        raise RolloutError(f"{repo.name}: {exc}") from exc


def active_plans(cfg: Config, repo: Path, name: str, base: str) -> list[str]:
    """Plans that run or are open: a held driver lock, or a checked-out plan branch with open steps."""
    found = set()
    for lock in (cfg.work / name).glob("*/.lock"):
        with lock.open("rb") as stream:
            try:
                fcntl.flock(stream, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                found.add(lock.parent.name)
    branches = [line[len("branch refs/heads/"):] for line in
                text(repo, "worktree", "list", "--porcelain").splitlines()
                if line.startswith("branch refs/heads/")]
    revisions = [base] + [b for b in branches if b.startswith("plan/")]
    for revision in revisions:
        for path, oid in files_at(repo, revision, "plans").items():
            parts = path.split("/")
            if len(parts) != 4 or parts[2] != "steps" or parts[1].lower() in ("archive", "for-each-plan", "template"):
                continue
            if revision != base and parts[1] != revision.split("/", 1)[1]:
                continue
            if front_matter(blob(repo, oid).decode("utf-8", "replace")).get("status") != "done":
                found.add(parts[1])
    return sorted(found)

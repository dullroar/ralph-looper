#!/usr/bin/env python3
"""Run me when: I change the stop rules for retries, or I need to know why a step stopped early.

Decide if another attempt of a step can help. Both drivers call this tool after a failed attempt.
Design: plans/archive/test-scheduling/design.md, section "Stop rules for retries".

  retry.py word FILE
      Print the last STEP-RESULT word of a worker output file: done, partial, blocked or none.
  retry.py decide [--output FILE | --result WORD] --timeout true|false --route R
                  --tree-before T --tree-after T [--last-tree T] --base C [--last-base C]
      Print `retry`, or `stop REASON`. REASON is worker-blocked, no-progress, timeout-no-progress,
      unchanged-repeat or script-unchanged.
  retry.py failed WORK STEP --attempt N [decide flags]
      Decide, save the decision in WORK/retry/STEP.pending, print `VERDICT REASON ATTEMPT`.
      Without --last-tree and --last-base it uses the last failed attempt that `settle` kept.
  retry.py pending WORK STEP
      Print the saved line of a decision that was not applied (a stop in the middle). Exit 1 if none.
  retry.py settle WORK STEP
      Keep the tree and plan commit of the failed attempt for the next decision. Remove the pending file.
  retry.py last WORK STEP
      Print `TREE BASE` of the last failed attempt, with `-` for an unknown value.
  retry.py forget WORK STEP
      Remove all retry state of a step (the step merged).

A worker word can stop a step. It can never pass one: the gate decides. Python standard library only.
Exit codes: 0 ok, 1 nothing pending, 2 bad input."""
import json
import os
import re
import sys
import tempfile
from pathlib import Path

WORDS = ("done", "partial", "blocked")
RESULT_LINE = re.compile(r"STEP-RESULT:[ \t]+(?:[^\s|]+[ \t]+)?(done|partial|blocked)\b(?!\|)")
REASONS = ("worker-blocked", "no-progress", "timeout-no-progress", "unchanged-repeat", "script-unchanged")


class Bad(Exception):
    pass


def result_word(text: str) -> str:
    """The word of the last STEP-RESULT line, or `none`."""
    found = RESULT_LINE.findall(text)
    return found[-1] if found else "none"


def decide(result: str, timeout: bool, route: str, tree_before: str, tree_after: str,
           last_tree: str, base: str, last_base: str) -> tuple[str, str]:
    """Return ("retry", "") or ("stop", reason). The order of the rules is the order of the design table."""
    if result == "blocked":
        return "stop", "worker-blocked"
    if route == "script" and (not last_base or last_base == base):
        return "stop", "script-unchanged"
    no_progress = bool(tree_before) and tree_before == tree_after
    if timeout and no_progress:
        return "stop", "timeout-no-progress"
    if result == "partial" and no_progress:
        return "stop", "no-progress"
    if last_tree and tree_after == last_tree:
        return "stop", "unchanged-repeat"
    return "retry", ""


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


DECIDE_FLAGS = {"output", "result", "timeout", "route", "tree-before", "tree-after", "last-tree", "base",
                "last-base"}


def decide_from(flags) -> tuple[str, str]:
    if "output" in flags:
        try:
            word = result_word(Path(flags["output"]).read_text(encoding="utf-8", errors="replace"))
        except OSError:
            word = "none"
    else:
        word = flags.get("result", "none")
    if word not in WORDS + ("none",):
        raise Bad(f"bad result word '{word}'")
    if flags.get("timeout", "false") not in ("true", "false"):
        raise Bad("--timeout must be true or false")
    return decide(word, flags.get("timeout", "false") == "true", flags.get("route", ""),
                  flags.get("tree-before", ""), flags.get("tree-after", ""), flags.get("last-tree", ""),
                  flags.get("base", ""), flags.get("last-base", ""))


def state_dir(work, create=False) -> Path:
    d = Path(work) / "retry"
    if create:
        d.mkdir(parents=True, exist_ok=True)
    return d


def check_step(step: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", step):
        raise Bad("bad step id")


def write_atomic(path: Path, data: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def read_json(path: Path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def line_of(p: dict) -> str:
    return f"{p['verdict']} {p.get('reason') or '-'} {p['attempt']}"


def main(argv) -> int:
    try:
        if len(argv) < 2:
            raise Bad("usage: retry.py word|decide|failed|pending|settle|forget ...")
        cmd, args = argv[1], argv[2:]
        if cmd == "word":
            if len(args) != 1:
                raise Bad("usage: retry.py word FILE")
            try:
                print(result_word(Path(args[0]).read_text(encoding="utf-8", errors="replace")))
            except OSError:
                print("none")
            return 0
        if cmd == "decide":
            flags, rest = parse_flags(args, DECIDE_FLAGS)
            if rest:
                raise Bad("usage: retry.py decide [flags]")
            verdict, reason = decide_from(flags)
            print(f"{verdict} {reason}".strip())
            return 0
        if cmd == "failed":
            flags, rest = parse_flags(args, DECIDE_FLAGS | {"attempt"})
            if len(rest) != 2 or "attempt" not in flags or not flags["attempt"].isdigit():
                raise Bad("usage: retry.py failed WORK STEP --attempt N [decide flags]")
            check_step(rest[1])
            d = state_dir(rest[0], create=True)
            last = read_json(d / f"{rest[1]}.last") or {}   # the last failed attempt, kept by `settle`
            flags.setdefault("last-tree", str(last.get("tree") or ""))
            flags.setdefault("last-base", str(last.get("base") or ""))
            verdict, reason = decide_from(flags)
            pending = {"verdict": verdict, "reason": reason, "attempt": int(flags["attempt"]),
                       "tree": flags.get("tree-after", ""), "base": flags.get("base", "")}
            write_atomic(d / f"{rest[1]}.pending", pending)
            print(line_of(pending))
            return 0
        if cmd in ("pending", "settle", "forget"):
            if len(args) != 2:
                raise Bad(f"usage: retry.py {cmd} WORK STEP")
            check_step(args[1])
            d = state_dir(args[0])
            pend = d / f"{args[1]}.pending"
            last = d / f"{args[1]}.last"
            if cmd == "forget":
                for p in (pend, last):
                    p.unlink(missing_ok=True)
                return 0
            p = read_json(pend)
            if p is None or "verdict" not in p or "attempt" not in p:
                pend.unlink(missing_ok=True)   # a damaged file means no decision was saved
                return 1
            if cmd == "pending":
                print(line_of(p))
                return 0
            write_atomic(last, {"tree": p.get("tree", ""), "base": p.get("base", "")})
            pend.unlink(missing_ok=True)
            return 0
        if cmd == "last":
            if len(args) != 2:
                raise Bad("usage: retry.py last WORK STEP")
            check_step(args[1])
            last = read_json(state_dir(args[0]) / f"{args[1]}.last") or {}
            print(f"{last.get('tree') or '-'} {last.get('base') or '-'}")
            return 0
        raise Bad(f"unknown command '{cmd}'")
    except Bad as exc:
        print(f"retry: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))

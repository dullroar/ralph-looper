#!/usr/bin/env python3
"""Offline review evidence controller. Inputs and output are JSON; no launch is made."""
import argparse
import copy
import contextlib
import json
import os
import re
import sys
import tempfile
from decimal import Decimal, InvalidOperation
from pathlib import Path


class Invalid(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise Invalid(message)


def text(value):
    return isinstance(value, str) and bool(value.strip())


def strings(value):
    return isinstance(value, list) and all(text(x) for x in value)


def money(value):
    require(isinstance(value, str) and re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,6})?", value), "cost must be a decimal string with at most 12 whole and 6 fractional digits")
    try:
        n = Decimal(value)
    except InvalidOperation as exc:
        raise Invalid("invalid cost") from exc
    require(n.is_finite() and n >= 0, "invalid cost")
    return n


def revision(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[0-9a-f]{40}", value))


def replay(events):
    require(isinstance(events, list) and events, "missing events")
    state = {"rounds": [], "decisions": {}, "repairs": {}, "resolved": {}, "launches": set()}
    for index, event in enumerate(events):
        require(isinstance(event, dict) and text(event.get("type")), "invalid event")
        kind = event["type"]
        if index == 0:
            require(kind == "init", "first event must be init")
            require(text(event.get("target")), "target required")
            require(type(event.get("round_limit")) is int and 1 <= event["round_limit"] <= 3, "round limit must be 1 to 3")
            money(event.get("budget"))
            state["config"] = event
            continue
        require(kind != "init", "duplicate init")
        rounds = state["rounds"]
        current = rounds[-1] if rounds else None
        if kind == "reserve":
            require(not current or current.get("packet") is not None or current.get("abandoned"), "active round exists")
            require(len(rounds) < state["config"]["round_limit"], "round limit exhausted")
            require(not any(r.get("usage") is None and money(r["bound"]) > 0 for r in rounds), "unknown cost requires reconciliation")
            require(text(event.get("launch_id")) and event["launch_id"] not in state["launches"], "duplicate or missing launch ID")
            require(revision(event.get("base")) and revision(event.get("head")), "full base and head IDs required")
            require(text(event.get("contract")) and strings(event.get("required_checks")) and event["required_checks"] and len(set(event["required_checks"])) == len(event["required_checks"]), "contract and distinct required checks required")
            bound = money(event.get("bound"))
            if bound > 0:
                require(event.get("owner_approved") is True and event.get("enforceable_limit") is True, "paid launch needs owner approval and enforceable limit")
            charged = sum((money(r["usage"]) if r.get("usage") is not None else money(r["bound"]) for r in rounds), Decimal(0))
            require(charged + bound <= money(state["config"]["budget"]), "cost envelope exhausted")
            if current and current.get("packet") is not None:
                require(all(f["severity"] == "improvement" or f["id"] in state["decisions"] for f in current["packet"]["findings"]), "prior findings need decisions")
            if current:
                for fid, decision in state["decisions"].items():
                    resolution = state["resolved"].get(fid, {})
                    if decision["decision"] == "accept" and decision["severity"] in ("critical", "major") and (resolution.get("base"), resolution.get("head")) != (event["base"], event["head"]):
                        repair = state["repairs"].get(fid)
                        require(repair and repair["gate"] == "pass" and repair["base"] == event["base"] and repair["head"] == event["head"], "accepted finding needs passing repair on candidate")
            state["launches"].add(event["launch_id"])
            rounds.append(dict(event, packet=None, usage=None, abandoned=False))
        elif kind == "complete":
            require(current is not None and current["packet"] is None and not current["abandoned"] and event.get("launch_id") == current["launch_id"], "no matching active round")
            packet = event.get("packet")
            require(isinstance(packet, dict) and packet.get("complete") is True, "complete review required")
            require(all(r["packet"]["reviewer"] != packet.get("reviewer") for r in rounds[:-1] if r["packet"] is not None), "reviewer must be independent of prior rounds")
            require(packet.get("base") == current["base"] and packet.get("head") == current["head"] and packet.get("contract") == current["contract"], "review revision or contract mismatch")
            require(all(text(packet.get(k)) for k in ("reviewer", "findings_ref", "remaining_risk")), "review evidence required")
            require(strings(packet.get("files")) and packet["files"] and strings(packet.get("paths")) and packet["paths"], "examined files and paths required")
            checks = packet.get("checks")
            require(isinstance(checks, dict) and all(text(k) and v in ("pass", "fail", "skipped") for k, v in checks.items()), "invalid checks")
            require(all(k in checks for k in current["required_checks"]), "required checks missing")
            findings = packet.get("findings")
            require(isinstance(findings, list), "findings required")
            seen = set()
            for finding in findings:
                require(isinstance(finding, dict) and all(text(finding.get(k)) for k in ("id", "requirement", "location", "scenario", "consequence", "repair", "verification", "evidence")), "incomplete finding")
                fid = finding["id"]
                require(fid not in seen and finding.get("severity") in ("critical", "major", "minor", "improvement"), "duplicate finding or invalid severity")
                seen.add(fid)
                if fid in state["decisions"]:
                    require(finding["evidence"] != state["decisions"][fid]["finding_evidence"], "reopening requires new evidence")
                    del state["decisions"][fid]
                    state["repairs"].pop(fid, None)
                    state["resolved"].pop(fid, None)
            confirmations = packet.get("confirmations")
            require(isinstance(confirmations, list), "confirmations required")
            for confirmation in confirmations:
                require(isinstance(confirmation, dict) and text(confirmation.get("id")) and text(confirmation.get("evidence")), "confirmation evidence required")
                fid = confirmation["id"]
                repair = state["repairs"].get(fid)
                require(fid not in seen and repair and repair["gate"] == "pass" and repair["base"] == current["base"] and repair["head"] == current["head"] and repair["round"] < len(rounds), "confirmation needs earlier passing repair on current candidate")
                state["resolved"][fid] = dict(confirmation, base=current["base"], head=current["head"])
            usage = event.get("usage")
            if usage is not None:
                require(money(usage) <= money(current["bound"]), "usage exceeds reserved bound")
            current["packet"] = packet
            current["usage"] = usage
        elif kind == "decide":
            require(current and current["packet"] is not None, "review required")
            finding = next((f for f in current["packet"]["findings"] if f["id"] == event.get("id")), None)
            require(finding is not None and finding["id"] not in state["decisions"], "finding missing or already decided")
            require(event.get("decision") in ("accept", "reject", "defer") and text(event.get("reason")) and text(event.get("evidence")), "decision reason and evidence required")
            state["decisions"][finding["id"]] = dict(event, severity=finding["severity"], finding_evidence=finding["evidence"], finding_head=current["head"])
        elif kind == "repair":
            fid = event.get("id")
            decision = state["decisions"].get(fid)
            require(current and current["packet"] is not None and decision and decision["decision"] == "accept" and decision["severity"] in ("critical", "major"), "accepted critical or major finding required")
            require(revision(event.get("base")) and revision(event.get("head")) and event["head"] != decision["finding_head"] and event.get("gate") in ("pass", "fail") and text(event.get("gate_evidence")), "new repair revision and gate evidence required")
            state["repairs"][fid] = dict(event, round=len(rounds))
            state["resolved"].pop(fid, None)
        elif kind == "abandon":
            require(current and current["packet"] is None and not current["abandoned"] and event.get("launch_id") == current["launch_id"] and text(event.get("reason")), "active launch and reason required")
            usage = event.get("usage")
            if usage is not None:
                require(money(usage) <= money(current["bound"]), "usage exceeds reserved bound")
            current["usage"] = usage
            current["abandoned"] = True
        elif kind == "reconcile":
            target = next((r for r in rounds if r["launch_id"] == event.get("launch_id")), None)
            require(target is not None and (target["packet"] is not None or target["abandoned"]) and target["usage"] is None, "no unknown completed usage")
            require(text(event.get("evidence")) and money(event.get("usage")) <= money(target["bound"]), "usage evidence or bound invalid")
            target["usage"] = event["usage"]
        else:
            raise Invalid("unknown event type")
    return state


def outcome(state, base, head):
    require(revision(base) and revision(head), "full current base and head required")
    rounds = state["rounds"]
    if not rounds:
        return "not_started", "reserve a review"
    current = rounds[-1]
    if (base, head) != (current["base"], current["head"]):
        return "stale", "review the current base and head"
    if current["abandoned"]:
        if any(r["usage"] is None and money(r["bound"]) > 0 for r in rounds):
            return "unknown_cost", "reconcile usage"
        if len(rounds) >= state["config"]["round_limit"]:
            return "round_limit", "escalate the incomplete review"
        return "incomplete", "reserve a new review"
    if current["packet"] is None:
        return "incomplete", "complete the review or investigate the launch"
    if any(r["usage"] is None and money(r["bound"]) > 0 for r in rounds):
        return "unknown_cost", "reconcile usage"
    packet = current["packet"]
    failed = [k for k in current["required_checks"] if packet["checks"][k] != "pass"]
    if failed:
        detail = ", ".join(f"{k} ({packet['checks'][k]})" for k in failed)
        if len(rounds) >= state["config"]["round_limit"]:
            return "failed_gate", f"escalate failed required checks; round limit exhausted: {detail}"
        return "failed_gate", f"resolve findings and checks, then reserve a new review: {detail}"
    if any(f["severity"] != "improvement" and f["id"] not in state["decisions"] for f in packet["findings"]):
        return "missing_decision", "decide each finding"
    unresolved = [fid for fid, d in state["decisions"].items() if d["severity"] in ("critical", "major") and (d["decision"] == "defer" or (d["decision"] == "accept" and (state["resolved"].get(fid, {}).get("base"), state["resolved"].get(fid, {}).get("head")) != (base, head)))]
    if unresolved:
        if len(rounds) >= state["config"]["round_limit"]:
            return "round_limit", "escalate the unresolved findings"
        if any(state["repairs"].get(fid, {}).get("gate") == "fail" for fid in unresolved):
            return "failed_gate", "repair and pass the gate"
        return "unresolved", "repair accepted findings and review again"
    return "ready", "operator may consider publication"


@contextlib.contextmanager
def locked(path):
    # Atomic directory creation works on both supported shells. A killed process
    # can leave the lock behind; the operator must inspect it before removal.
    lock = Path(str(path) + ".lock")
    try:
        lock.mkdir()
    except FileExistsError as exc:
        raise Invalid("record locked; inspect and remove stale lock only after the process stops") from exc
    try:
        yield
    finally:
        lock.rmdir()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("init", "reserve", "complete", "decide", "repair", "abandon", "reconcile", "status"))
    parser.add_argument("record")
    parser.add_argument("--input", help="JSON event data file")
    parser.add_argument("--base", help="current full base commit ID for status")
    parser.add_argument("--head", help="current full candidate commit ID for status")
    args = parser.parse_args()
    path = Path(args.record)
    try:
        with locked(path):
            return run(args, path)
    except (Invalid, OSError, ValueError, TypeError, KeyError) as exc:
        message = str(exc)
        result = {"round limit exhausted": "round_limit", "cost envelope exhausted": "cost_limit", "unknown cost requires reconciliation": "unknown_cost"}.get(message, "invalid")
        print(json.dumps({"outcome": result, "next_action": message}), file=sys.stderr)
        return 1


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"duplicate JSON key: {key}")
        result[key] = value
    return result


def run(args, path):
    if args.command == "init":
        require(not path.exists(), "record already exists")
        events = []
    else:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
        require(isinstance(data, dict) and set(data) == {"version", "events"} and type(data["version"]) is int and data["version"] == 1, "invalid record")
        events = data["events"]
        replay(events)
    if args.command == "status":
        state = replay(events)
        result, action = outcome(state, args.base, args.head)
        print(json.dumps({"outcome": result, "next_action": action, "prior_decisions": state["decisions"]}, sort_keys=True))
        return 0 if result == "ready" else 2
    require(args.input is not None, "--input required")
    event = json.loads(Path(args.input).read_text(encoding="utf-8"), object_pairs_hook=unique_object)
    require(isinstance(event, dict) and "type" not in event, "input must be an event object without type")
    event["type"] = args.command
    candidate = copy.deepcopy(events) + [event]
    replay(candidate)
    # Replace only after validation and a complete write in the same directory.
    fd, temp = tempfile.mkstemp(prefix=".review-cycle-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump({"version": 1, "events": candidate}, stream, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
    print(json.dumps({"outcome": "recorded", "event": args.command}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Exercise the offline review controller through its public CLI."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "lib/review_cycle.py"
A, B, C, D = (c * 40 for c in "abcd")


class Cycle(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "cycle.json"
        self.input = Path(self.temp.name) / "input.json"

    def call(self, command, data=None, base=A, head=B, code=0):
        args = [sys.executable, str(CLI), command, str(self.path)]
        if data is not None:
            self.input.write_text(json.dumps(data), encoding="utf-8")
            args += ["--input", str(self.input)]
        if command == "status":
            args += ["--base", base, "--head", head]
        result = subprocess.run(args, text=True, capture_output=True)
        self.assertEqual(result.returncode, code, result.stderr or result.stdout)
        return json.loads(result.stdout or result.stderr)

    def init(self, budget="0", limit=3):
        self.call("init", {"target": "plan:sample", "round_limit": limit, "budget": budget})

    def reserve(self, launch="one", base=A, head=B, bound="0", code=0):
        return self.call("reserve", {"launch_id": launch, "base": base, "head": head, "contract": "contract-v1", "required_checks": ["tests"], "bound": bound, "owner_approved": True, "enforceable_limit": True}, code=code)

    def packet(self, base=A, head=B, findings=None, reviewer="reviewer-one", check="pass", confirmations=None):
        return {"complete": True, "base": base, "head": head, "contract": "contract-v1", "reviewer": reviewer, "findings_ref": "review.json", "files": ["lib/x.py"], "paths": ["lib/"], "checks": {"tests": check}, "remaining_risk": "none known", "findings": findings or [], "confirmations": confirmations or []}

    def finding(self, evidence="test fails"):
        return {"id": "F1", "severity": "major", "requirement": "safe input", "location": "lib/x.py:1", "scenario": "empty input", "consequence": "crash", "repair": "check input", "verification": "run test", "evidence": evidence}

    def complete(self, packet=None, launch="one", usage="0", code=0):
        return self.call("complete", {"launch_id": launch, "packet": packet or self.packet(), "usage": usage}, code=code)

    def decide(self):
        self.call("decide", {"id": "F1", "decision": "accept", "reason": "valid", "evidence": "reproduced"})

    def repair(self, gate="pass"):
        self.call("repair", {"id": "F1", "base": C, "head": D, "gate": gate, "gate_evidence": "test result"})

    def test_zero_cost_and_stale(self):
        self.init()
        self.assertEqual(self.call("status", code=2)["outcome"], "not_started")
        self.reserve()
        self.assertEqual(self.call("status", code=2)["outcome"], "incomplete")
        self.complete()
        self.assertEqual(self.call("status")["outcome"], "ready")
        for base, head in [(C, B), (A, D), (C, D)]:
            self.assertEqual(self.call("status", base=base, head=head, code=2)["outcome"], "stale")

    def test_repair_and_independent_confirmation(self):
        self.init()
        self.reserve()
        self.complete(self.packet(findings=[self.finding()]))
        self.assertEqual(self.call("status", code=2)["outcome"], "missing_decision")
        self.decide()
        self.assertEqual(self.call("status", code=2)["outcome"], "unresolved")
        self.repair("fail")
        self.assertEqual(self.call("status", code=2)["outcome"], "failed_gate")
        self.reserve("two", C, D, code=1)
        self.repair()
        self.reserve("two", C, D)
        self.complete(self.packet(C, D, reviewer="reviewer-two", confirmations=[{"id": "F1", "evidence": "test passed"}]), "two")
        result = self.call("status", base=C, head=D)
        self.assertEqual(result["outcome"], "ready")
        self.assertEqual(result["prior_decisions"]["F1"]["evidence"], "reproduced")

    def test_reopen_requires_new_evidence(self):
        self.init()
        self.reserve()
        self.complete(self.packet(findings=[self.finding()]))
        self.decide()
        self.repair()
        self.reserve("two", C, D)
        self.complete(self.packet(C, D, findings=[self.finding()], reviewer="reviewer-two"), "two", code=1)
        self.complete(self.packet(C, D, findings=[self.finding("new failing case")], reviewer="reviewer-two"), "two")
        self.assertEqual(self.call("status", base=C, head=D, code=2)["outcome"], "missing_decision")

    def test_skipped_checks_and_invalid_packet(self):
        self.init()
        self.reserve()
        bad = self.packet()
        del bad["paths"]
        self.complete(bad, code=1)
        self.complete(self.packet(check="skipped"))
        self.assertEqual(self.call("status", code=2)["outcome"], "failed_gate")

    def test_duplicate_and_restart_unknown_cost(self):
        self.init("3")
        self.reserve(bound="2")
        self.reserve(code=1)
        self.complete(usage=None)
        self.assertEqual(self.call("status", code=2)["outcome"], "unknown_cost")
        self.assertEqual(self.reserve("two", bound="1", code=1)["outcome"], "unknown_cost")
        self.call("reconcile", {"launch_id": "one", "usage": "1", "evidence": "usage report"})
        self.reserve("two", bound="2")
        self.complete(self.packet(reviewer="reviewer-two"), "two", usage="2")
        self.assertEqual(self.call("status")["outcome"], "ready")

    def test_limits_and_malformed_record(self):
        self.init("1", 1)
        self.assertEqual(self.reserve(bound="2", code=1)["outcome"], "cost_limit")
        self.reserve(bound="1")
        self.complete(usage="1")
        self.assertEqual(self.reserve("two", code=1)["outcome"], "round_limit")
        self.path.write_text('{"version": 1, "events": []}', encoding="utf-8")
        self.call("status", code=1)

    def test_paid_approval_and_contract_mismatch(self):
        self.init("1")
        bad = {"launch_id": "one", "base": A, "head": B, "contract": "v1", "required_checks": ["tests"], "bound": "1", "owner_approved": False, "enforceable_limit": True}
        self.call("reserve", bad, code=1)
        self.reserve(bound="1")
        packet = self.packet()
        packet["head"] = D
        self.complete(packet, usage="1", code=1)

    def test_abandon_crash_and_resume(self):
        self.init("2")
        self.reserve(bound="1")
        self.call("abandon", {"launch_id": "one", "reason": "reviewer stopped", "usage": None})
        self.assertEqual(self.call("status", code=2)["outcome"], "unknown_cost")
        self.assertEqual(self.reserve("two", bound="1", code=1)["outcome"], "unknown_cost")
        self.call("reconcile", {"launch_id": "one", "usage": "1", "evidence": "usage report"})
        self.reserve("two", bound="1")
        self.complete(self.packet(reviewer="reviewer-two"), "two", usage="1")
        self.assertEqual(self.call("status")["outcome"], "ready")

    def test_concurrent_reservations_and_stale_lock(self):
        self.init()
        self.input.write_text(json.dumps({"launch_id": "one", "base": A, "head": B, "contract": "v1", "required_checks": ["tests"], "bound": "0"}), encoding="utf-8")
        args = [sys.executable, str(CLI), "reserve", str(self.path), "--input", str(self.input)]
        processes = [subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(8)]
        results = [p.communicate() or p.returncode for p in processes]
        self.assertEqual(sum(p.returncode == 0 for p in processes), 1, results)
        self.assertEqual(len(json.loads(self.path.read_text())["events"]), 2)
        lock = Path(str(self.path) + ".lock")
        lock.mkdir()
        self.call("status", code=1)
        lock.rmdir()
        self.assertEqual(self.call("status", code=2)["outcome"], "incomplete")

    def test_confirmed_fix_requires_review_on_new_revision(self):
        self.init()
        self.reserve()
        self.complete(self.packet(findings=[self.finding()]))
        self.decide()
        self.repair()
        self.reserve("two", C, D)
        self.complete(self.packet(C, D, reviewer="reviewer-two", confirmations=[{"id": "F1", "evidence": "test passed"}]), "two")
        self.reserve("three", A, B, code=1)
        self.assertEqual(self.call("status", base=A, head=B, code=2)["outcome"], "stale")

    def test_completed_cycle_mutations_block_handoff(self):
        self.init()
        self.reserve()
        self.complete(self.packet(findings=[self.finding()]))
        self.decide()
        self.repair()
        self.reserve("two", C, D)
        self.complete(self.packet(C, D, reviewer="reviewer-two", confirmations=[{"id": "F1", "evidence": "test passed"}]), "two")
        self.assertEqual(self.call("status", base=C, head=D)["outcome"], "ready")
        clean = self.path.read_text(encoding="utf-8")

        # The passing repair evidence stays in place when the candidate changes.
        stale = self.call("status", base=C, head=A, code=2)
        self.assertEqual(stale["outcome"], "stale")
        self.assertIn("review the current base and head", stale["next_action"])

        for kind, expected in (("decide", "accepted critical or major finding required"),
                               ("repair", "new repair revision and gate evidence required")):
            with self.subTest(mutation=kind):
                record = json.loads(clean)
                event = next(e for e in record["events"] if e["type"] == kind)
                if kind == "decide":
                    record["events"].remove(event)
                else:
                    event["gate"] = "skipped"
                self.path.write_text(json.dumps(record), encoding="utf-8")
                result = self.call("status", base=C, head=D, code=1)
                self.assertIn(expected, str(result))
                self.path.write_text(clean, encoding="utf-8")
                self.assertEqual(self.call("status", base=C, head=D)["outcome"], "ready")

    def test_optional_improvements_do_not_block(self):
        self.init()
        self.reserve()
        improvement = self.finding()
        improvement["severity"] = "improvement"
        self.complete(self.packet(findings=[improvement]))
        self.assertEqual(self.call("status")["outcome"], "ready")
        self.reserve("two")
        self.complete(self.packet(reviewer="reviewer-two"), "two")
        self.assertEqual(self.call("status")["outcome"], "ready")
        self.assertEqual(json.loads(self.path.read_text())["events"][2]["packet"]["findings"][0], improvement)

    def test_failed_required_check_next_actions(self):
        self.init(limit=2)
        self.reserve()
        self.complete(self.packet(check="skipped"))
        first = self.call("status", code=2)
        self.assertEqual(first["outcome"], "failed_gate")
        self.assertIn("reserve a new review", first["next_action"])
        self.assertIn("tests (skipped)", first["next_action"])
        self.reserve("two")
        self.complete(self.packet(reviewer="reviewer-two", check="fail"), "two")
        last = self.call("status", code=2)
        self.assertEqual(last["outcome"], "failed_gate")
        self.assertIn("round limit exhausted", last["next_action"])
        self.assertIn("tests (fail)", last["next_action"])

    def test_reject_duplicate_json_keys_and_boolean_version(self):
        self.init()
        self.path.write_text('{"version":true,"events":[]}', encoding="utf-8")
        self.call("status", code=1)
        self.path.write_text('{"version":1,"version":1,"events":[]}', encoding="utf-8")
        self.call("status", code=1)
        self.path.unlink()
        self.input.write_text('{"target":"x","target":"y","round_limit":1,"budget":"0"}', encoding="utf-8")
        result = subprocess.run([sys.executable, str(CLI), "init", str(self.path), "--input", str(self.input)], text=True, capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("duplicate JSON key", result.stderr)


if __name__ == "__main__":
    unittest.main()

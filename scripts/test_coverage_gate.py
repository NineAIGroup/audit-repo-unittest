#!/usr/bin/env python3
"""NIN-904: coverage gate list semantics (target/require-if-present)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import coverage_gate

REPORT = {"files": {
    "scripts/auditctl.py": {"summary": {"percent_covered": 85.0}},
    "scripts/report_pack.py": {"summary": {"percent_covered": 82.9}},
    "scripts/score_rubric.py": {"summary": {"percent_covered": 50.0}},
}}


class CoverageGateTest(unittest.TestCase):
    def test_floor_pass_and_fail(self):
        ok, lines = coverage_gate.evaluate(
            REPORT, ["scripts/auditctl.py"], 80)
        self.assertTrue(ok, lines)
        ok, lines = coverage_gate.evaluate(
            REPORT, ["scripts/report_pack.py"], 90)
        self.assertFalse(ok)
        self.assertIn("FAIL", lines[0])

    def test_missing_from_report_fails(self):
        ok, lines = coverage_gate.evaluate(
            REPORT, ["scripts/audit_adapter.py"], 80)
        self.assertFalse(ok)
        self.assertIn("not in coverage report", lines[0])

    def test_target_warns_without_failing(self):
        ok, lines = coverage_gate.evaluate(
            REPORT, ["scripts/auditctl.py"], 80, target=90)
        self.assertTrue(ok, lines)
        self.assertTrue(any("BELOW-TARGET" in ln for ln in lines))

    def test_require_if_present_absent_skips(self):
        ok, lines = coverage_gate.evaluate(
            REPORT, ["scripts/auditctl.py"], 80,
            require_if_present=["scripts/score_rubric.py"],
            exists=lambda name: False)
        self.assertTrue(ok, lines)
        self.assertTrue(any("SKIP-ABSENT" in ln for ln in lines))

    def test_require_if_present_present_is_gated(self):
        # Once score_rubric.py lands it cannot escape the floor.
        ok, lines = coverage_gate.evaluate(
            REPORT, ["scripts/auditctl.py"], 80,
            require_if_present=["scripts/score_rubric.py"],
            exists=lambda name: True)
        self.assertFalse(ok)
        self.assertTrue(any(
            "FAIL scripts/score_rubric.py" in ln for ln in lines))


if __name__ == "__main__":
    unittest.main()

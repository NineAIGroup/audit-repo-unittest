#!/usr/bin/env python3
"""Tests for repeatability.py (NIN-893 A13)."""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import repeatability as rp


def payload():
    return {
        "repo_unchanged": True,
        "baseline_runs": [
            {"run": 1, "outcome": "pass", "warnings": 12,
             "order": "normal"},
            {"run": 2, "outcome": "pass", "warnings": 12,
             "order": "shuffled"},
            {"run": 3, "outcome": "pass", "warnings": 10,
             "order": "normal"},
        ],
        "warnings_budget": {"previous": 20, "current": 12},
        "fresh_clone_setup": {"status": "pass",
                              "evidence": "clone+install log"},
        "headline_a": {"tests": 100, "killed": 9},
        "headline_b": {"tests": 100, "killed": 9},
    }


class RepeatTest(unittest.TestCase):
    def test_identical_headline_passes(self):
        report = rp.assess(payload())
        self.assertEqual(report["result"], "PASS")
        self.assertEqual(report["flakiness_rate"], 0.0)
        self.assertEqual(report["warnings_trend"], "down")
        self.assertIn("shuffled", report["orders_used"])

    def test_flaky_run_measured(self):
        p = payload()
        p["baseline_runs"][1]["outcome"] = "fail"
        report = rp.assess(p)
        self.assertEqual(report["flaky_runs"], 1)
        self.assertAlmostEqual(report["flakiness_rate"], 1 / 3, 3)

    def test_raised_budget_fails_ratchet(self):
        p = payload()
        p["warnings_budget"] = {"previous": 10, "current": 20}
        report = rp.assess(p)
        self.assertEqual(report["result"], "FAIL")
        self.assertFalse(
            report["checks"]["warnings_ratchet_not_raised"])

    def test_warnings_over_budget_fails(self):
        p = payload()
        p["warnings_budget"]["current"] = 5
        self.assertEqual(rp.assess(p)["result"], "FAIL")

    def test_not_checked_needs_reason(self):
        p = payload()
        p["fresh_clone_setup"] = {"status": "not_checked"}
        with self.assertRaises(rp.RepeatError):
            rp.assess(p)
        p["fresh_clone_setup"]["reason"] = "no network in sandbox"
        self.assertEqual(rp.assess(p)["result"], "PASS")

    def test_unclassified_headline_diff_fails(self):
        p = payload()
        p["headline_b"]["killed"] = 8
        report = rp.assess(p)
        self.assertEqual(report["result"], "FAIL")
        self.assertEqual(report["unclassified_diff_fields"],
                         ["killed"])
        p["diff_classifications"] = {"killed": "judgement"}
        self.assertEqual(rp.assess(p)["result"], "PASS")

    def test_single_run_refused(self):
        p = payload()
        p["baseline_runs"] = p["baseline_runs"][:1]
        with self.assertRaises(rp.RepeatError):
            rp.assess(p)


if __name__ == "__main__":
    unittest.main()

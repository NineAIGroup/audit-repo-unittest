#!/usr/bin/env python3
"""Tests for cost_ledger.py (NIN-893 A14)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cost_ledger as cl


def payload():
    return {
        "rating": "Useful with important gaps",
        "agent": {"operator_id": "op-1", "model": "model-x"},
        "stages": [
            {"stage": "plan", "wall_seconds": 120, "tokens": 5000,
             "cost": 0.42, "currency": "USD"},
            {"stage": "core", "wall_seconds": 480, "tokens": 20000,
             "cost": 1.58, "currency": "USD"},
        ],
    }


class CostTest(unittest.TestCase):
    def test_totals_and_report_line(self):
        report = cl.assess(payload())
        self.assertEqual(report["total_wall_seconds"], 600)
        self.assertEqual(report["total_tokens"], 25000)
        self.assertEqual(report["total_cost"], 2.0)
        self.assertIn("Useful with important gaps",
                      report["report_line"])
        self.assertIn("2.00 USD", report["report_line"])

    def test_missing_cost_is_not_checked_not_zero(self):
        p = payload()
        del p["stages"][1]["cost"], p["stages"][1]["currency"]
        del p["stages"][1]["tokens"]
        report = cl.assess(p)
        self.assertIsNone(report["total_cost"])
        self.assertEqual(report["cost_status"], "not_checked")
        self.assertIsNone(report["total_tokens"])
        self.assertIn("not_checked", report["report_line"])

    def test_untimed_stage_refused(self):
        p = payload()
        del p["stages"][0]["wall_seconds"]
        with self.assertRaises(cl.CostError):
            cl.assess(p)

    def test_cost_without_currency_and_mixed_refused(self):
        p = payload()
        del p["stages"][0]["currency"]
        with self.assertRaises(cl.CostError):
            cl.assess(p)
        p = payload()
        p["stages"][1]["currency"] = "HKD"
        with self.assertRaises(cl.CostError):
            cl.assess(p)

    def test_missing_agent_identity_refused(self):
        p = payload()
        p["agent"] = {"operator_id": "op-1"}
        with self.assertRaises(cl.CostError):
            cl.assess(p)


if __name__ == "__main__":
    unittest.main()

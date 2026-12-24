#!/usr/bin/env python3
"""Tests for score_rubric.py (NIN-891 A9 draft).

Calibration points: the packaged example (atcp-poc-shaped) must
recompute to its published 80 / 85.6 from category points alone;
synthetic weak/strong points must separate. Synthetic points are
labelled synthetic — real A1 controls are still pending, so the
rubric stays uncalibrated."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import score_rubric as sr

ROOT = Path(__file__).resolve().parent.parent
RUBRIC = json.loads(
    (ROOT / "templates" / "score-rubric.v1.json").read_text("utf-8"))
CATS = [c["id"] for c in RUBRIC["categories"]]


def payload(pcts=None, points=None, **extra):
    entries = []
    for i, cid in enumerate(CATS):
        e = {"id": cid, "evidence": f"pack/{cid}.log"}
        if points is not None:
            e["points"] = points[i]
        else:
            e["pct"] = pcts[i]
        entries.append(e)
    return {"rubric_version": RUBRIC["rubric_version"],
            "categories": entries, **extra}


class ScoreTest(unittest.TestCase):
    def test_example_recomputes_80_and_85_6(self):
        # Category points from templates/examples/audit-summary.json
        result = sr.compute_score(
            RUBRIC, payload(points=[19, 23, 13, 17, 3, 5],
                            open_p0=True, ci_present=False))
        self.assertEqual(result["overall_score_100"], 80.0)
        self.assertEqual(result["suite_quality_score_100"], 85.6)
        self.assertEqual(result["band"],
                         "Useful with important gaps")
        self.assertEqual(result["gate_readiness"], "not_ready")
        self.assertIn("open_p0", result["caps_triggered"])
        self.assertIn("missing_ci", result["caps_triggered"])

    def test_synthetic_weak_and_strong_separate(self):
        weak = sr.compute_score(
            RUBRIC, payload(pcts=[40, 30, 50, 35, 40, 30],
                            open_p0=True, ci_present=False))
        strong = sr.compute_score(
            RUBRIC, payload(pcts=[95, 92, 90, 90, 90, 85],
                            open_p0=False, ci_present=True))
        self.assertLess(weak["overall_score_100"], 60)
        self.assertGreaterEqual(strong["overall_score_100"], 90)
        self.assertNotEqual(weak["band"], strong["band"])
        self.assertEqual(strong["gate_readiness"],
                         "no_cap_triggered")

    def test_output_labels_version_and_calibration(self):
        result = sr.compute_score(
            RUBRIC, payload(pcts=[90] * 6, ci_present=True))
        self.assertEqual(result["rubric_version"],
                         "auditor-score/1.0")
        self.assertEqual(result["calibration_status"],
                         "uncalibrated")
        self.assertFalse(result["score_is_gate_basis"])

    def test_version_mismatch_refused(self):
        bad = payload(pcts=[90] * 6)
        bad["rubric_version"] = "auditor-score/9.9"
        with self.assertRaises(sr.ScoreError):
            sr.compute_score(RUBRIC, bad)

    def test_missing_unknown_and_no_evidence_refused(self):
        missing = payload(pcts=[90] * 6)
        missing["categories"] = missing["categories"][:-1]
        with self.assertRaises(sr.ScoreError):
            sr.compute_score(RUBRIC, missing)
        unknown = payload(pcts=[90] * 6)
        unknown["categories"][0]["id"] = "vibes"
        with self.assertRaises(sr.ScoreError):
            sr.compute_score(RUBRIC, unknown)
        no_ev = payload(pcts=[90] * 6)
        del no_ev["categories"][0]["evidence"]
        with self.assertRaises(sr.ScoreError):
            sr.compute_score(RUBRIC, no_ev)

    def test_out_of_range_and_inconsistent_refused(self):
        with self.assertRaises(sr.ScoreError):
            sr.compute_score(RUBRIC, payload(pcts=[101] + [90] * 5))
        inconsistent = payload(points=[19, 23, 13, 17, 3, 5])
        inconsistent["categories"][0]["pct"] = 10
        with self.assertRaises(sr.ScoreError):
            sr.compute_score(RUBRIC, inconsistent)

    def test_gate_critical_below_50_caps(self):
        result = sr.compute_score(
            RUBRIC, payload(pcts=[90, 40, 90, 90, 90, 90],
                            ci_present=True))
        self.assertEqual(result["gate_readiness"], "not_ready")
        self.assertIn("gate_critical_below_50pct:mutation_guarding",
                      result["caps_triggered"])


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Tests for score_rubric.py (NIN-891 A9, revised NIN-899).

Arithmetic separation checks (synthetic, not calibration):
the packaged example must recompute to 80 / 85.6 from deduction
ledgers alone; synthetic weak/strong inputs must separate.
Synthetic points are labelled synthetic — real A1 controls are
still pending, so the rubric stays uncalibrated."""
import copy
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
RULES = {c["id"]: c["deduction_rules"]
         for c in RUBRIC["categories"]}


def ledger_for(cid, pct):
    """Allocate (100 - pct) deduction points across the rules."""
    remaining = round(100.0 - pct, 6)
    ledger = []
    for rule in RULES[cid]:
        if remaining <= 0:
            break
        points = min(float(rule["cap"]), remaining)
        ledger.append({"rule": rule["id"], "points": points,
                       "evidence": f"pack/{cid}.log"})
        remaining = round(remaining - points, 6)
    if remaining > 0:
        raise AssertionError(f"cannot express pct {pct} for {cid}")
    return ledger


def payload(pcts=None, points=None, open_p0=False, ci_present=True,
            **extra):
    entries = []
    for i, cat in enumerate(RUBRIC["categories"]):
        cid = cat["id"]
        pct = (100.0 * points[i] / cat["weight"]
               if points is not None else pcts[i])
        entries.append({"id": cid, "ledger": ledger_for(cid, pct),
                        "evidence": f"pack/{cid}.log"})
    findings = ([{"severity": "P0", "status": "open",
                  "evidence": "pack/findings.json"}]
                if open_p0 else [])
    ci_evidence = ([{"ref": "ci/run-1"}] if ci_present else [])
    return {"rubric_version": RUBRIC["rubric_version"],
            "findings": findings, "ci_evidence": ci_evidence,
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
        self.assertEqual(result["score_status"], "complete")
        self.assertEqual(result["derived_gate_inputs"],
                         {"open_p0": True, "ci_present": False})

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
        result = sr.compute_score(RUBRIC, payload(pcts=[90] * 6))
        self.assertEqual(result["rubric_version"],
                         "auditor-score/0.1-draft")
        self.assertEqual(result["calibration_status"],
                         "uncalibrated")
        self.assertFalse(result["score_is_gate_basis"])

    def test_version_mismatch_refused(self):
        bad = payload(pcts=[90] * 6)
        bad["rubric_version"] = "auditor-score/1.0"
        with self.assertRaises(sr.ScoreError):
            sr.compute_score(RUBRIC, bad)

    def test_calibrated_status_refused_in_draft(self):
        rubric = copy.deepcopy(RUBRIC)
        rubric["calibration_status"] = "calibrated"
        with self.assertRaises(sr.ScoreError):
            sr.compute_score(rubric, payload(pcts=[90] * 6))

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

    def test_bare_pct_and_points_refused(self):
        bare = payload(pcts=[90] * 6)
        bare["categories"][0] = {"id": CATS[0], "pct": 90,
                                 "evidence": "pack/x.log"}
        with self.assertRaises(sr.ScoreError):
            sr.compute_score(RUBRIC, bare)
        bare["categories"][0] = {"id": CATS[0], "points": 18,
                                 "evidence": "pack/x.log"}
        with self.assertRaises(sr.ScoreError):
            sr.compute_score(RUBRIC, bare)

    def test_ledger_unknown_rule_over_cap_no_evidence(self):
        unknown = payload(pcts=[90] * 6)
        unknown["categories"][0]["ledger"] = [
            {"rule": "vibes", "points": 5,
             "evidence": "pack/x.log"}]
        with self.assertRaises(sr.ScoreError):
            sr.compute_score(RUBRIC, unknown)
        over_cap = payload(pcts=[90] * 6)
        first_rule = RULES[CATS[0]][0]
        over_cap["categories"][0]["ledger"] = [
            {"rule": first_rule["id"],
             "points": first_rule["cap"] + 1,
             "evidence": "pack/x.log"}]
        with self.assertRaises(sr.ScoreError):
            sr.compute_score(RUBRIC, over_cap)
        no_ev = payload(pcts=[90] * 6)
        no_ev["categories"][0]["ledger"] = [
            {"rule": first_rule["id"], "points": 5}]
        with self.assertRaises(sr.ScoreError):
            sr.compute_score(RUBRIC, no_ev)

    def test_not_checked_incomplete_no_renormalise(self):
        data = payload(pcts=[90] * 6)
        data["categories"][2] = {
            "id": "coverage", "not_checked": True,
            "reason": "no coverage tool for this runtime"}
        result = sr.compute_score(RUBRIC, data)
        self.assertEqual(result["score_status"], "incomplete")
        self.assertIsNone(result["overall_score_100"])
        self.assertIsNone(result["suite_quality_score_100"])
        self.assertIsNone(result["band"])
        self.assertEqual(result["excluded_categories"],
                         [{"id": "coverage",
                           "reason": "no coverage tool for "
                                     "this runtime"}])
        no_reason = payload(pcts=[90] * 6)
        no_reason["categories"][2] = {"id": "coverage",
                                      "not_checked": True}
        with self.assertRaises(sr.ScoreError):
            sr.compute_score(RUBRIC, no_reason)

    def test_derived_gate_inputs_contradiction_refused(self):
        lying = payload(pcts=[90] * 6, open_p0=True)
        lying["open_p0"] = False
        with self.assertRaises(sr.ScoreError):
            sr.compute_score(RUBRIC, lying)
        lying_ci = payload(pcts=[90] * 6, ci_present=False)
        lying_ci["ci_present"] = True
        with self.assertRaises(sr.ScoreError):
            sr.compute_score(RUBRIC, lying_ci)
        no_findings = payload(pcts=[90] * 6)
        del no_findings["findings"]
        with self.assertRaises(sr.ScoreError):
            sr.compute_score(RUBRIC, no_findings)

    def test_gate_critical_below_50_caps(self):
        result = sr.compute_score(
            RUBRIC, payload(pcts=[90, 40, 90, 90, 90, 90]))
        self.assertEqual(result["gate_readiness"], "not_ready")
        self.assertIn("gate_critical_below_50pct:mutation_guarding",
                      result["caps_triggered"])


if __name__ == "__main__":
    unittest.main()

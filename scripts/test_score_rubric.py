"""Tests for score_rubric (A9 / NIN-891, draft rubric)."""
import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import score_rubric as sr

ROOT = Path(__file__).resolve().parent.parent
RUBRIC = json.loads((ROOT / "templates/score-rubric.v1-draft.json")
                    .read_text(encoding="utf-8"))


def evidence(pct=90, **kw):
    data = {"categories": [
        {"id": c["id"], "pct": pct, "evidence_refs": ["pack/x"]}
        for c in RUBRIC["categories"]]}
    data.update(kw)
    return data


class ScoreRubricTest(unittest.TestCase):
    def test_draft_rubric_valid_and_labelled(self):
        self.assertEqual(sr.validate_rubric(RUBRIC), [])
        self.assertEqual(RUBRIC["status"], "DRAFT-PENDING-APPROVAL")
        self.assertEqual(RUBRIC["calibration_status"], "uncalibrated")
        self.assertIsNone(RUBRIC["approval"]["approved_by"])

    def test_score_arithmetic_and_front_page(self):
        result = sr.compute_score(RUBRIC, evidence(90))
        self.assertEqual(result["overall_score_100"], 90)
        self.assertEqual(result["suite_quality_score_100"], 90)
        self.assertFalse(result["score_is_gate_basis"])
        page = sr.front_page(result, "2 P1 findings")
        self.assertTrue(page.startswith("Grade"))
        self.assertIn("Appendix index: score 90", page)
        self.assertIn("uncalibrated", page)

    def test_caps_override_score(self):
        result = sr.compute_score(RUBRIC, evidence(100, open_p0=True))
        self.assertEqual(result["gate_readiness"], "not_ready")

    def test_missing_evidence_and_inconsistency_fail(self):
        data = evidence()
        data["categories"][0]["evidence_refs"] = []
        with self.assertRaises(ValueError):
            sr.compute_score(RUBRIC, data)
        data = evidence()
        data["categories"][0]["points"] = 1  # pct 90 of 20 != 1
        with self.assertRaises(ValueError):
            sr.compute_score(RUBRIC, data)
        data = evidence()
        del data["categories"][0]
        with self.assertRaises(ValueError):
            sr.compute_score(RUBRIC, data)

    def test_recompute_packed_example_matches(self):
        summary = json.loads(
            (ROOT / "templates/examples/audit-summary.json")
            .read_text(encoding="utf-8"))
        result = sr.recompute_summary(RUBRIC, summary)
        checks = result["recompute_checks"]
        self.assertTrue(checks["match"], checks)
        self.assertEqual(checks["overall_recomputed"], 80)
        self.assertEqual(checks["suite_recomputed"], 85.6)

    def test_synthetic_calibration_cannot_mark_calibrated(self):
        points = json.loads(
            (ROOT / "templates/examples/"
             "score-calibration-synthetic.json")
            .read_text(encoding="utf-8"))
        result = sr.calibrate(RUBRIC, points)
        self.assertTrue(result["separation"]["separates"])
        self.assertFalse(result["can_mark_calibrated"])

    def test_calibrated_without_approver_refused(self):
        rubric = copy.deepcopy(RUBRIC)
        rubric["calibration_status"] = "calibrated"
        self.assertTrue(sr.validate_rubric(rubric))
        rubric["categories"][0]["weight"] = 21
        self.assertTrue(any("sum" in p
                            for p in sr.validate_rubric(rubric)))


if __name__ == "__main__":
    unittest.main()

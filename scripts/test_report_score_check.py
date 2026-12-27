#!/usr/bin/env python3
"""Tests for report_score_check.py (NIN-899)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import report_score_check as rc

VERSION = "auditor-score/0.1-draft"


class ReportScoreCheckTest(unittest.TestCase):
    def test_labelled_non_headline_score_passes(self):
        text = ("# Rating: Useful with important gaps\n"
                "\nFindings first.\n"
                f"Appendix score: 80.0/100 ({VERSION}, "
                "uncalibrated)\n")
        self.assertEqual(
            rc.check_report(text, VERSION, "uncalibrated"), [])

    def test_unlabelled_score_fails(self):
        text = "# Rating: Useful\n\nThe score is 80.0/100.\n"
        violations = rc.check_report(text, VERSION, "uncalibrated")
        self.assertTrue(any("without adjacent" in v
                            for v in violations))

    def test_headline_score_fails_even_if_labelled(self):
        text = (f"# Score 80.0/100 ({VERSION}, uncalibrated)\n"
                "\nFindings.\n")
        violations = rc.check_report(text, VERSION, "uncalibrated")
        self.assertTrue(any("headline" in v for v in violations))

    def test_cross_repo_comparison_flagged(self):
        text = ("# Rating: Useful\n"
                "\nHigher than the other repo on score.\n")
        violations = rc.check_report(text, VERSION, "uncalibrated")
        self.assertTrue(any("cross-repo" in v
                            for v in violations))

    def test_no_score_no_violation(self):
        text = "# Rating: Useful\n\nFindings only, no number.\n"
        self.assertEqual(
            rc.check_report(text, VERSION, "uncalibrated"), [])


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""NIN-887 A3b: script-harness evidence validates, recomputes, and
keeps unmeasurable dimensions honestly not_checked (null)."""
import csv
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVAL = ROOT / "evals" / "script-harness"
sys.path.insert(0, str(ROOT / "scripts"))
import report_pack  # noqa: E402


class TestScriptHarnessProofEvidence(unittest.TestCase):
    def setUp(self):
        self.report = json.loads(
            (EVAL / "evidence" / "report.json").read_text())
        rows = list(csv.DictReader(
            (EVAL / "evidence" / "mutation-summary.tsv")
            .read_text().splitlines(), delimiter="\t"))
        self.rows = [r for r in rows if r["id"] != "baseline"]

    def test_report_validates(self):
        self.assertEqual(report_pack.validate_report(self.report), [])

    def test_numbers_recompute(self):
        killed = sum(r["result"] == "KILLED" for r in self.rows)
        survived = sum(r["result"] == "SURVIVED" for r in self.rows)
        self.assertEqual(self.report["mutations"]["killed"], killed)
        self.assertEqual(self.report["mutations"]["survived"], survived)
        self.assertEqual(
            [r["id"] for r in self.rows if r["result"] == "SURVIVED"],
            ["M2"])  # deliberate B2 internal-punctuation gap
        log = (EVAL / "evidence" / "baseline.log").read_text()
        passed = int(re.search(r"checks: (\d+) passed", log).group(1))
        self.assertEqual(self.report["metrics"]["tests_passed"], passed)

    def test_unmeasurable_dimensions_not_invented(self):
        cov = self.report["coverage"]
        self.assertIsNone(cov["coverage_pct"])
        self.assertIn("not_checked", cov["tool"])
        self.assertIsNone(self.report["metrics"]["assertions"])
        self.assertTrue(any("not_checked" in limit
                            for limit in self.report["limits"]))

    def test_harness_is_framework_free(self):
        src = (EVAL / "sample" / "run_checks.py").read_text()
        for framework in ("unittest", "pytest"):
            self.assertNotIn(f"import {framework}", src)

    def test_tampered_report_fails_validation(self):
        bad = json.loads(json.dumps(self.report))
        bad["mutations"]["killed"] += 1
        self.assertTrue(report_pack.validate_report(bad))


if __name__ == "__main__":
    unittest.main()

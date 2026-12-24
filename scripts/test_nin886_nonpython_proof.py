#!/usr/bin/env python3
"""NIN-886 A3a: committed evidence must validate and recompute.

Node is not required in CI: this checks the packaged evidence
(report.json + mutation-summary.tsv + baseline.log) against each
other and against report_pack's validator. Re-running the live
proof is evals/nonpython-node/run_proof.py (needs node).
"""
import csv
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVAL = ROOT / "evals" / "nonpython-node"
sys.path.insert(0, str(ROOT / "scripts"))
import report_pack  # noqa: E402


class TestNonPythonProofEvidence(unittest.TestCase):
    def setUp(self):
        self.report = json.loads((EVAL / "evidence" / "report.json").read_text())
        rows = list(csv.DictReader(
            (EVAL / "evidence" / "mutation-summary.tsv")
            .read_text().splitlines(), delimiter="\t"))
        self.rows = [r for r in rows if r["id"] != "baseline"]

    def test_report_validates(self):
        self.assertEqual(report_pack.validate_report(self.report), [])

    def test_mutation_numbers_recompute(self):
        killed = sum(r["result"] == "KILLED" for r in self.rows)
        survived = sum(r["result"] == "SURVIVED" for r in self.rows)
        self.assertEqual(self.report["mutations"]["killed"], killed)
        self.assertEqual(self.report["mutations"]["survived"], survived)
        self.assertEqual(self.report["mutations"]["total_sampled"],
                         len(self.rows))
        # The deliberate B2 gap must be the survived finding.
        self.assertEqual(
            [r["id"] for r in self.rows if r["result"] == "SURVIVED"],
            ["M2"])
        self.assertEqual(len(self.report["findings"]), survived)

    def test_baseline_numbers_recompute(self):
        log = (EVAL / "evidence" / "baseline.log").read_text()
        passed = int(re.search(r"pass (\d+)", log).group(1))
        self.assertEqual(self.report["metrics"]["tests_passed"], passed)

    def test_config_is_the_only_adaptation(self):
        cfg = json.loads((EVAL / "audit-config.json").read_text())
        self.assertEqual(cfg["command"][0], "node")
        self.assertEqual(len(cfg["mutations"]), len(self.rows))

    def test_tampered_report_fails_validation(self):
        bad = json.loads(json.dumps(self.report))
        bad["mutations"]["killed"] += 1
        self.assertTrue(report_pack.validate_report(bad))


if __name__ == "__main__":
    unittest.main()

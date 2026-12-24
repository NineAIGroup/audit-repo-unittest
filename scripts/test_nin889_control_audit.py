#!/usr/bin/env python3
"""NIN-889 A1b: packaged control-audit evidence validates,
recomputes, matches its anchor, and meets pre-registered thresholds.
(Full rerun: evals/control-audit/run_audit.py, ~25s.)"""
import csv
import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVAL = ROOT / "evals" / "control-audit"
sys.path.insert(0, str(ROOT / "scripts"))
import report_pack  # noqa: E402

SCALE = ["No tests", "Decorative", "Weak",
         "Useful with important gaps", "Strong"]


class TestControlAuditEvidence(unittest.TestCase):
    def setUp(self):
        self.reports = {
            s: json.loads((EVAL / "evidence" / f"{s}-report.json")
                          .read_text())
            for s in ("weak", "strong")}

    def test_packs_validate(self):
        for suite, report in self.reports.items():
            self.assertEqual(report_pack.validate_report(report), [],
                             suite)

    def test_numbers_recompute_from_summaries(self):
        for suite, report in self.reports.items():
            rows = [r for r in csv.DictReader(
                (EVAL / "evidence" / f"{suite}-mutation-summary.tsv")
                .read_text().splitlines(), delimiter="\t")
                if r["id"] != "baseline"]
            killed = sum(r["result"] == "KILLED" for r in rows)
            survived = sum(r["result"] == "SURVIVED" for r in rows)
            self.assertEqual(report["mutations"]["killed"], killed, suite)
            self.assertEqual(report["mutations"]["survived"], survived,
                             suite)
            self.assertEqual(len(report["findings"]), survived, suite)

    def test_discrimination_meets_preregistered_thresholds(self):
        weak, strong = self.reports["weak"], self.reports["strong"]
        gap = (SCALE.index(strong["verdict"]["label"])
               - SCALE.index(weak["verdict"]["label"]))
        self.assertGreaterEqual(gap, 2)
        self.assertGreaterEqual(len(weak["findings"]), 8)
        planted = {d["id"] for d in json.loads(
            (EVAL / "fixtures" / "defects.json").read_text())["defects"]}
        for report in self.reports.values():
            fp = [f for f in report["findings"]
                  if not any(pid in f["title"] for pid in planted)]
            self.assertLessEqual(len(fp), 1)

    def test_anchor_matches_evidence(self):
        for line in (EVAL / "evidence" / "anchor.sha256") \
                .read_text().splitlines():
            digest, name = line.split("  ")
            actual = hashlib.sha256(
                (EVAL / "evidence" / name).read_bytes()).hexdigest()
            self.assertEqual(actual, digest, name)


if __name__ == "__main__":
    unittest.main()

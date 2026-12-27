#!/usr/bin/env python3
"""Tests for blind_rerun.py (NIN-890 A2). Synthetic records only:
these prove the harness, never that a blind rerun happened."""
import copy
import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import blind_rerun as br

NOW = datetime(2026, 12, 25, 3, 0, tzinfo=timezone.utc)


def record(operator="operator-b", score=78, rating="Useful",
           keys=("f1", "f2", "f3", "f4", "f5")):
    return {
        "operator_id": operator,
        "started_at": "2026-12-25T01:00:00+00:00",
        "rating": rating,
        "score_100": score,
        "findings": [{"key": k, "severity": "P1", "title": k}
                     for k in keys],
        "mutations": [{"id": "m1", "result": "KILLED"},
                      {"id": "m2", "result": "SURVIVED"}],
    }


def baseline():
    return record(operator="operator-seq2", score=80)


class FreezeTest(unittest.TestCase):
    def test_freeze_stamps_hash_and_time(self):
        frozen = br.freeze(record(), now=NOW)
        self.assertEqual(frozen["frozen_at"], NOW.isoformat())
        self.assertEqual(frozen["findings_sha256"],
                         br.payload_hash(frozen))

    def test_refreeze_refused(self):
        with self.assertRaises(br.BlindRerunError):
            br.freeze(br.freeze(record(), now=NOW), now=NOW)

    def test_tampered_after_freeze_fails(self):
        frozen = br.freeze(record(), now=NOW)
        frozen["score_100"] = 99
        with self.assertRaises(br.BlindRerunError):
            br.verify_frozen(frozen)

    def test_unfrozen_diff_refused(self):
        with self.assertRaises(br.BlindRerunError):
            br.diff_records(baseline(), record(), "operator-seq2",
                            now=NOW)

    def test_bad_severity_and_duplicate_key_refused(self):
        bad = record()
        bad["findings"][0]["severity"] = "critical"
        with self.assertRaises(br.BlindRerunError):
            br.freeze(bad, now=NOW)
        dup = record(keys=("f1", "f1"))
        with self.assertRaises(br.BlindRerunError):
            br.freeze(dup, now=NOW)


class DiffTest(unittest.TestCase):
    def diff(self, rerun, classifications=None, seq2="operator-seq2"):
        return br.diff_records(baseline(), rerun, seq2,
                               classifications or {},
                               now=NOW + timedelta(hours=1))

    def test_identical_within_tolerance_passes(self):
        ok, report = self.diff(br.freeze(record(), now=NOW))
        self.assertTrue(ok, report)
        self.assertEqual(report["p0p1_overlap_pct_jaccard"], 100.0)
        self.assertEqual(report["score_diff"], 2)

    def test_same_operator_fails(self):
        rerun = br.freeze(record(operator="operator-seq2"), now=NOW)
        ok, report = self.diff(rerun)
        self.assertFalse(ok)
        self.assertFalse(report["checks"]["operator_distinct"])

    def test_low_overlap_fails_even_when_classified(self):
        rerun = br.freeze(record(keys=("f1", "x1", "x2")), now=NOW)
        ok, report = self.diff(rerun, {"f2": "missed", "f3": "missed",
                                       "f4": "missed", "f5": "missed",
                                       "x1": "judgement",
                                       "x2": "false_positive"})
        self.assertFalse(ok)
        self.assertFalse(report["checks"]["p0p1_overlap_ge_80pct"])

    def test_unclassified_non_overlap_fails(self):
        # 4/6 Jaccard = 66.7% also fails overlap; use 9/11 = 81.8%
        # so only the classification check can fail.
        base = record(operator="operator-seq2", score=80,
                      keys=tuple(f"f{i}" for i in range(10)))
        rerun = br.freeze(
            record(keys=tuple(f"f{i}" for i in range(9)) + ("x1",)),
            now=NOW)
        ok, report = br.diff_records(base, rerun, "operator-seq2",
                                     {}, now=NOW + timedelta(hours=1))
        self.assertFalse(ok)
        self.assertTrue(report["checks"]["p0p1_overlap_ge_80pct"])
        self.assertEqual(sorted(report["unclassified"]), ["f9", "x1"])
        ok, _ = br.diff_records(
            base, rerun, "operator-seq2",
            {"f9": "missed", "x1": "judgement"},
            now=NOW + timedelta(hours=1))
        self.assertTrue(ok)

    def test_rating_or_score_outside_tolerance_fails(self):
        ok, report = self.diff(br.freeze(record(rating="Weak"),
                                         now=NOW))
        self.assertFalse(report["checks"]["rating_identical"])
        ok, report = self.diff(br.freeze(record(score=70), now=NOW))
        self.assertFalse(report["checks"]["score_diff_le_5"])

    def test_mutation_diff_disclosed_not_hidden(self):
        rerun_rec = record()
        rerun_rec["mutations"] = [{"id": "m1", "result": "SURVIVED"},
                                  {"id": "m3", "result": "KILLED"}]
        ok, report = self.diff(br.freeze(rerun_rec, now=NOW))
        self.assertTrue(ok)  # disclosed, judgement call for human
        self.assertEqual(report["mutation_diff"]["only_baseline"],
                         ["m2"])
        self.assertEqual(report["mutation_diff"]["only_rerun"], ["m3"])
        self.assertEqual(report["mutation_diff"]["result_changed"],
                         ["m1"])

    def test_freeze_after_diff_time_fails(self):
        rerun = br.freeze(record(), now=NOW + timedelta(hours=2))
        ok, report = self.diff(rerun)
        self.assertFalse(report["checks"]["freeze_precedes_diff"])


if __name__ == "__main__":
    unittest.main()

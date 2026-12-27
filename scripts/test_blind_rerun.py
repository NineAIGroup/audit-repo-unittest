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


BASIS = {"damage": "synthetic damage",
         "reachability": "synthetic reachability",
         "evidence_gap": "synthetic gap",
         "compensating_guard": "none synthetic"}


def record(operator="operator-b", score=78, rating="Useful",
           keys=("f1", "f2", "f3", "f4", "f5")):
    return {
        "operator_id": operator,
        "started_at": "2026-12-25T01:00:00+00:00",
        "rating": rating,
        "score_100": score,
        "severity_anchor_version": "a2-severity-anchor-v1",
        "boundary_probe_attestation": {
            "entries_checked": 3,
            "classes_probed": ["absent", "explicit_null",
                               "empty_collection"],
            "evidence_pointer": "inventory#boundary-probes",
        },
        "findings": [{"key": k, "severity": "P1", "title": k,
                      "severity_basis": dict(BASIS)}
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

    def test_missing_attestation_freeze_refused(self):
        rec = record()
        del rec["boundary_probe_attestation"]
        with self.assertRaises(br.BlindRerunError):
            br.freeze(rec, now=NOW)

    def test_zero_entries_without_reason_refused(self):
        rec = record()
        rec["boundary_probe_attestation"]["entries_checked"] = 0
        rec["boundary_probe_attestation"]["classes_probed"] = []
        with self.assertRaises(br.BlindRerunError):
            br.freeze(rec, now=NOW)
        rec["boundary_probe_attestation"]["not_probed_reason"] = \
            "no structured entry points (synthetic)"
        br.freeze(rec, now=NOW)  # reason recorded: shape is valid

    def test_unknown_probe_class_refused(self):
        rec = record()
        rec["boundary_probe_attestation"]["classes_probed"] = \
            ["absent", "vibes"]
        with self.assertRaises(br.BlindRerunError):
            br.freeze(rec, now=NOW)

    def test_attestation_tamper_after_freeze_fails_hash(self):
        frozen = br.freeze(record(), now=NOW)
        frozen["boundary_probe_attestation"]["entries_checked"] = 99
        with self.assertRaises(br.BlindRerunError):
            br.verify_frozen(frozen)

    def test_p1_without_severity_basis_refused(self):
        rec = record()
        del rec["findings"][0]["severity_basis"]
        with self.assertRaises(br.BlindRerunError):
            br.freeze(rec, now=NOW)
        rec = record()
        rec["findings"][0]["severity_basis"]["damage"] = "  "
        with self.assertRaises(br.BlindRerunError):
            br.freeze(rec, now=NOW)

    def test_score_out_of_range_refused(self):
        for score in (101, -1):
            with self.assertRaises(br.BlindRerunError):
                br.freeze(record(score=score), now=NOW)

    def test_started_at_after_frozen_at_refused(self):
        rec = record()
        rec["started_at"] = "2026-12-25T04:00:00+00:00"
        frozen = br.freeze(rec, now=NOW)
        with self.assertRaises(br.BlindRerunError):
            br.verify_frozen(frozen)

    def test_attestation_coherence_refused(self):
        rec = record()
        rec["boundary_probe_attestation"]["classes_probed"] = []
        with self.assertRaises(br.BlindRerunError):
            br.freeze(rec, now=NOW)  # entries > 0, no classes
        rec = record()
        rec["boundary_probe_attestation"]["entries_checked"] = 0
        rec["boundary_probe_attestation"]["not_probed_reason"] = \
            "synthetic"
        with self.assertRaises(br.BlindRerunError):
            br.freeze(rec, now=NOW)  # entries 0, classes present
        rec = record()
        rec["boundary_probe_attestation"]["classes_probed"] = \
            ["absent", "absent"]
        with self.assertRaises(br.BlindRerunError):
            br.freeze(rec, now=NOW)  # duplicate class

    def test_bogus_anchor_version_freeze_refused(self):
        rec = record()
        rec["severity_anchor_version"] = "my-own-anchor-v9"
        with self.assertRaises(br.BlindRerunError):
            br.freeze(rec, now=NOW)

    def test_non_string_key_and_mutation_id_refused(self):
        rec = record()
        rec["findings"][0]["key"] = 42
        with self.assertRaises(br.BlindRerunError):
            br.freeze(rec, now=NOW)
        rec = record()
        rec["mutations"][0]["id"] = 42
        with self.assertRaises(br.BlindRerunError):
            br.freeze(rec, now=NOW)
        rec = record()
        rec["mutations"][1]["id"] = rec["mutations"][0]["id"]
        with self.assertRaises(br.BlindRerunError):
            br.freeze(rec, now=NOW)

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
        ok, report = self.diff(rerun, {
            "f2": "missed", "f3": "missed",
            "f4": "missed", "f5": "missed",
            "x1": {"class": "judgement", "rationale": "grade call",
                   "anchor_ref": "a2-severity-anchor-v1"},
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
        ok, report = br.diff_records(
            base, rerun, "operator-seq2",
            {"f9": "missed",
             "x1": {"class": "judgement",
                    "rationale": "grade call",
                    "anchor_ref": "a2-severity-anchor-v1"}},
            now=NOW + timedelta(hours=1))
        self.assertTrue(ok, report)
        self.assertEqual(report["classifications"]["x1"],
                         "judgement")
        self.assertEqual(
            report["classifications_legacy_string"], ["f9"])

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

    def _overlap_pair(self):
        base = record(operator="operator-seq2", score=80,
                      keys=tuple(f"f{i}" for i in range(10)))
        rerun = br.freeze(
            record(keys=tuple(f"f{i}" for i in range(9)) + ("x1",)),
            now=NOW)
        return base, rerun

    def test_judgement_bare_string_unclassified(self):
        base, rerun = self._overlap_pair()
        ok, report = br.diff_records(
            base, rerun, "operator-seq2",
            {"f9": "missed", "x1": "judgement"},
            now=NOW + timedelta(hours=1))
        self.assertFalse(ok)
        self.assertEqual(report["unclassified"], ["x1"])
        self.assertIsNone(report["classifications"]["x1"])

    def test_judgement_dict_without_anchor_ref_unclassified(self):
        base, rerun = self._overlap_pair()
        ok, report = br.diff_records(
            base, rerun, "operator-seq2",
            {"f9": {"class": "missed", "rationale": "not seen"},
             "x1": {"class": "judgement",
                    "rationale": "grade call"}},
            now=NOW + timedelta(hours=1))
        self.assertFalse(ok)
        self.assertEqual(report["unclassified"], ["x1"])

    def test_anchor_version_mismatch_fails_check(self):
        base = baseline()
        base["severity_anchor_version"] = "a2-severity-anchor-v0"
        ok, report = br.diff_records(
            base, br.freeze(record(), now=NOW), "operator-seq2",
            {}, now=NOW + timedelta(hours=1))
        self.assertFalse(ok)
        self.assertFalse(
            report["checks"]["severity_anchor_same_version"])

    def test_baseline_operator_mismatch_fails_check(self):
        ok, report = self.diff(br.freeze(record(), now=NOW),
                               seq2="operator-someone-else")
        self.assertFalse(ok)
        self.assertFalse(
            report["checks"]["baseline_operator_matches"])
        self.assertTrue(report["checks"]["operator_distinct"])

    def test_legacy_baseline_diff_marked_legacy(self):
        base = baseline()
        del base["boundary_probe_attestation"]
        del base["severity_anchor_version"]
        ok, report = br.diff_records(
            base, br.freeze(record(), now=NOW), "operator-seq2",
            {}, now=NOW + timedelta(hours=1))
        # Tolerances pass, but a legacy baseline cannot claim a
        # new-protocol pass.
        self.assertFalse(ok, report)
        self.assertEqual(report["result"], "FAIL")
        self.assertTrue(report["baseline_legacy"])
        self.assertTrue(report["baseline_legacy_no_attestation"])
        self.assertIn("boundary_probe_attestation",
                      report["baseline_legacy_reasons"])
        self.assertIn("severity_anchor_version",
                      report["baseline_legacy_reasons"])
        self.assertFalse(report["checks"]["protocol_current"])
        for check in ("p0p1_overlap_ge_80pct", "rating_identical",
                      "score_diff_le_5",
                      "severity_anchor_same_version"):
            self.assertTrue(report["checks"][check], check)

    def test_partial_new_baseline_is_legacy(self):
        # Attestation present, anchor + basis missing: still
        # legacy, tolerances pass but protocol_current fails.
        base = baseline()
        del base["severity_anchor_version"]
        del base["findings"][0]["severity_basis"]
        ok, report = br.diff_records(
            base, br.freeze(record(), now=NOW), "operator-seq2",
            {}, now=NOW + timedelta(hours=1))
        self.assertFalse(ok, report)
        self.assertTrue(report["baseline_legacy"])
        self.assertFalse(report["baseline_legacy_no_attestation"])
        self.assertIn("severity_anchor_version",
                      report["baseline_legacy_reasons"])
        self.assertIn("severity_basis:f1",
                      report["baseline_legacy_reasons"])
        self.assertFalse(report["checks"]["protocol_current"])
        self.assertTrue(report["checks"]["p0p1_overlap_ge_80pct"])

    def test_judgement_anchor_ref_mismatch_unclassified(self):
        base, rerun = self._overlap_pair()
        ok, report = br.diff_records(
            base, rerun, "operator-seq2",
            {"f9": {"class": "missed", "rationale": "not seen"},
             "x1": {"class": "judgement",
                    "rationale": "grade call",
                    "anchor_ref": "a2-severity-anchor-v0"}},
            now=NOW + timedelta(hours=1))
        self.assertFalse(ok)
        self.assertEqual(report["unclassified"], ["x1"])

    def test_classifications_not_a_dict_refused(self):
        with self.assertRaises(br.BlindRerunError):
            br.diff_records(baseline(), br.freeze(record(), now=NOW),
                            "operator-seq2", ["missed"],
                            now=NOW + timedelta(hours=1))

    def test_freeze_after_diff_time_fails(self):
        rerun = br.freeze(record(), now=NOW + timedelta(hours=2))
        ok, report = self.diff(rerun)
        self.assertFalse(report["checks"]["freeze_precedes_diff"])


if __name__ == "__main__":
    unittest.main()

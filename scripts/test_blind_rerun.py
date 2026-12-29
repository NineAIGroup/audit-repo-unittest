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


def edge_checklist(status="probed"):
    items = []
    for item_id in br.EDGE_CHECKLIST_ITEMS:
        if status == "probed":
            items.append({
                "item_id": item_id, "status": "probed",
                "evidence_pointer":
                    "inventory#edge-input-checklist"})
        else:
            items.append({
                "item_id": item_id, "status": "not_applicable",
                "reason": "synthetic: shape absent"})
    return {"version": br.CURRENT_EDGE_CHECKLIST, "items": items}


def record(operator="operator-b", score=78, rating="Useful",
           keys=("f1", "f2", "f3", "f4", "f5")):
    return {
        "operator_id": operator,
        "started_at": "2026-12-25T01:00:00+00:00",
        "rating": rating,
        "score_100": score,
        "severity_anchor_version": "a2-severity-anchor-v1",
        "edge_input_checklist": edge_checklist(),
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
        # NIN-927 coherence: entries_checked == 0 cannot claim
        # any checklist item probed, so the checklist must be
        # all not_applicable for the shape to be valid.
        rec["edge_input_checklist"] = edge_checklist(
            status="not_applicable")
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
        self.assertEqual(
            report["p0p1_overlap_pct_jaccard_auxiliary"], 100.0)
        self.assertEqual(report["p0p1_baseline_recall_pct"], 100.0)
        self.assertEqual(report["score_diff"], 2)

    def test_same_operator_fails(self):
        rerun = br.freeze(record(operator="operator-seq2"), now=NOW)
        ok, report = self.diff(rerun)
        self.assertFalse(ok)
        self.assertFalse(report["checks"]["operator_distinct"])

    def test_low_recall_fails_even_when_classified(self):
        rerun = br.freeze(record(keys=("f1", "x1", "x2")), now=NOW)
        ok, report = self.diff(rerun, {
            "f2": "missed", "f3": "missed",
            "f4": "missed", "f5": "missed",
            "x1": {"class": "judgement", "rationale": "grade call",
                   "anchor_ref": "a2-severity-anchor-v1"},
            "x2": "false_positive"})
        self.assertFalse(ok)
        self.assertFalse(
            report["checks"]["p0p1_baseline_recall_ge_80pct"])
        self.assertEqual(report["p0p1_baseline_recall_pct"], 20.0)

    def test_unclassified_non_overlap_fails(self):
        # 9/10 recall = 90% passes the recall gate, so only the
        # classification check can fail.
        base = record(operator="operator-seq2", score=80,
                      keys=tuple(f"f{i}" for i in range(10)))
        rerun = br.freeze(
            record(keys=tuple(f"f{i}" for i in range(9)) + ("x1",)),
            now=NOW)
        ok, report = br.diff_records(base, rerun, "operator-seq2",
                                     {}, now=NOW + timedelta(hours=1))
        self.assertFalse(ok)
        self.assertTrue(
            report["checks"]["p0p1_baseline_recall_ge_80pct"])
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
        # Raw ids m1/m2/m3 canonicalise to M01/M02/M03 in the diff.
        self.assertEqual(report["mutation_diff"]["only_baseline"],
                         ["M02"])
        self.assertEqual(report["mutation_diff"]["only_rerun"],
                         ["M03"])
        self.assertEqual(report["mutation_diff"]["result_changed"],
                         ["M01"])
        self.assertEqual(
            report["mutation_id_canonicalisation"]["baseline"],
            {"m1": "M01", "m2": "M02"})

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
        for check in ("p0p1_baseline_recall_ge_80pct",
                      "rating_identical",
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
        self.assertTrue(
            report["checks"]["p0p1_baseline_recall_ge_80pct"])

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


class EdgeChecklistTest(unittest.TestCase):
    def test_complete_checklist_freezes(self):
        br.freeze(record(), now=NOW)
        # All not_applicable is coherent only when no entries
        # were checked (with a recorded reason).
        rec = record()
        rec["edge_input_checklist"] = edge_checklist(
            status="not_applicable")
        rec["boundary_probe_attestation"] = {
            "entries_checked": 0, "classes_probed": [],
            "evidence_pointer": "inventory#boundary-probes",
            "not_probed_reason": "synthetic: no entry points"}
        br.freeze(rec, now=NOW)

    def test_all_not_applicable_with_entries_refused(self):
        # entries_checked > 0 but nothing probed: incoherent.
        rec = record()
        rec["edge_input_checklist"] = edge_checklist(
            status="not_applicable")
        with self.assertRaises(br.BlindRerunError):
            br.freeze(rec, now=NOW)

    def test_probed_reason_and_na_evidence_refused(self):
        rec = record()
        rec["edge_input_checklist"]["items"][0]["reason"] = \
            "also not applicable (synthetic)"
        with self.assertRaises(br.BlindRerunError):
            br.freeze(rec, now=NOW)  # probed + reason
        rec = record()
        rec["edge_input_checklist"]["items"][0] = {
            "item_id": br.EDGE_CHECKLIST_ITEMS[0],
            "status": "not_applicable",
            "reason": "synthetic: shape absent",
            "evidence_pointer": "inventory#edge-input-checklist"}
        with self.assertRaises(br.BlindRerunError):
            br.freeze(rec, now=NOW)  # not_applicable + evidence

    def test_missing_checklist_freeze_refused(self):
        rec = record()
        del rec["edge_input_checklist"]
        with self.assertRaises(br.BlindRerunError):
            br.freeze(rec, now=NOW)

    def test_missing_duplicate_unknown_item_refused(self):
        rec = record()
        rec["edge_input_checklist"]["items"] = \
            rec["edge_input_checklist"]["items"][:-1]
        with self.assertRaises(br.BlindRerunError):
            br.freeze(rec, now=NOW)  # missing item
        rec = record()
        rec["edge_input_checklist"]["items"].append(
            dict(rec["edge_input_checklist"]["items"][0]))
        with self.assertRaises(br.BlindRerunError):
            br.freeze(rec, now=NOW)  # duplicate item
        rec = record()
        rec["edge_input_checklist"]["items"][0]["item_id"] = "vibes"
        with self.assertRaises(br.BlindRerunError):
            br.freeze(rec, now=NOW)  # unknown item

    def test_probed_without_evidence_refused(self):
        rec = record()
        del rec["edge_input_checklist"]["items"][0][
            "evidence_pointer"]
        with self.assertRaises(br.BlindRerunError):
            br.freeze(rec, now=NOW)

    def test_not_applicable_without_reason_refused(self):
        rec = record()
        rec["edge_input_checklist"] = edge_checklist(
            status="not_applicable")
        rec["edge_input_checklist"]["items"][0]["reason"] = "  "
        with self.assertRaises(br.BlindRerunError):
            br.freeze(rec, now=NOW)

    def test_wrong_checklist_version_refused(self):
        rec = record()
        rec["edge_input_checklist"]["version"] = "edge-input-v0"
        with self.assertRaises(br.BlindRerunError):
            br.freeze(rec, now=NOW)

    def test_zero_entries_cannot_claim_probed(self):
        rec = record()
        rec["boundary_probe_attestation"] = {
            "entries_checked": 0, "classes_probed": [],
            "evidence_pointer": "inventory#boundary-probes",
            "not_probed_reason": "synthetic: no entry points"}
        with self.assertRaises(br.BlindRerunError):
            br.freeze(rec, now=NOW)
        rec["edge_input_checklist"] = edge_checklist(
            status="not_applicable")
        br.freeze(rec, now=NOW)  # coherent: nothing probed

    def test_checklist_tamper_after_freeze_fails_hash(self):
        frozen = br.freeze(record(), now=NOW)
        frozen["edge_input_checklist"]["items"][0][
            "evidence_pointer"] = "elsewhere"
        with self.assertRaises(br.BlindRerunError):
            br.verify_frozen(frozen)

    def test_legacy_baseline_without_checklist(self):
        base = baseline()
        del base["edge_input_checklist"]
        ok, report = br.diff_records(
            base, br.freeze(record(), now=NOW), "operator-seq2",
            {}, now=NOW + timedelta(hours=1))
        self.assertFalse(ok, report)
        self.assertTrue(report["baseline_legacy"])
        self.assertIn("edge_input_checklist",
                      report["baseline_legacy_reasons"])
        self.assertFalse(report["checks"]["protocol_current"])
        self.assertTrue(
            report["checks"]["p0p1_baseline_recall_ge_80pct"])

    def test_legacy_baseline_old_checklist_version(self):
        # An older checklist version's item shape belongs to
        # that version: diff reports legacy instead of erroring
        # on the shape. A current-version checklist with a bad
        # shape still errors.
        base = baseline()
        base["edge_input_checklist"] = {
            "version": "edge-input-v0",
            "items": "shape from the old version"}
        ok, report = br.diff_records(
            base, br.freeze(record(), now=NOW), "operator-seq2",
            {}, now=NOW + timedelta(hours=1))
        self.assertFalse(ok, report)
        self.assertTrue(report["baseline_legacy"])
        self.assertIn("edge_input_checklist:version",
                      report["baseline_legacy_reasons"])
        self.assertFalse(report["checks"]["protocol_current"])
        self.assertTrue(
            report["checks"]["p0p1_baseline_recall_ge_80pct"])
        base = baseline()
        base["edge_input_checklist"]["items"] = \
            base["edge_input_checklist"]["items"][:-1]
        with self.assertRaises(br.BlindRerunError):
            br.diff_records(
                base, br.freeze(record(), now=NOW),
                "operator-seq2", {}, now=NOW + timedelta(hours=1))


class ThresholdTest(unittest.TestCase):
    def _diff(self, base_keys, rerun_keys, classifications=None):
        base = record(operator="operator-seq2", score=80,
                      keys=base_keys)
        rerun = br.freeze(record(keys=rerun_keys), now=NOW)
        return br.diff_records(base, rerun, "operator-seq2",
                               classifications or {},
                               now=NOW + timedelta(hours=1))

    def test_910_shape_still_fails(self):
        # 2 of 4 baseline found, 1 extra: recall 50%, Jaccard
        # 40% -- FAIL under the recall gate, as before.
        ok, report = self._diff(
            ("f1", "f2", "f3", "f4"), ("f1", "f2", "x1"),
            {"f3": "missed", "f4": "missed",
             "x1": {"class": "judgement",
                    "rationale": "grade call",
                    "anchor_ref": "a2-severity-anchor-v1"}})
        self.assertFalse(ok, report)
        self.assertEqual(report["p0p1_baseline_recall_pct"], 50.0)
        self.assertEqual(
            report["p0p1_overlap_pct_jaccard_auxiliary"], 40.0)
        self.assertFalse(
            report["checks"]["p0p1_baseline_recall_ge_80pct"])
        self.assertEqual(report["p0p1_counts"], {
            "baseline": 4, "rerun": 3, "intersection": 2,
            "union": 5, "missed": 2, "extra": 1})
        self.assertTrue(report["p0p1_small_denominator"])

    def test_full_recall_with_judgement_extras_passes(self):
        # 4/4 found + 2 judgement extras: Jaccard 66.7% failed
        # the old gate; recall 100% passes, extras adjudicated
        # by classification and disclosed via precision/Jaccard.
        ok, report = self._diff(
            ("f1", "f2", "f3", "f4"),
            ("f1", "f2", "f3", "f4", "x1", "x2"),
            {k: {"class": "judgement",
                 "rationale": "grade call",
                 "anchor_ref": "a2-severity-anchor-v1"}
             for k in ("x1", "x2")})
        self.assertTrue(ok, report)
        self.assertEqual(report["p0p1_baseline_recall_pct"], 100.0)
        self.assertEqual(
            report["p0p1_overlap_pct_jaccard_auxiliary"], 66.67)
        self.assertEqual(report["p0p1_precision_pct"], 66.67)
        self.assertTrue(report["p0p1_small_denominator"])
        self.assertNotIn("p0p1_overlap_ge_80pct",
                         report["checks"])
        self.assertEqual(report["classification_counts"], {
            "missed": 0, "false_positive": 0, "judgement": 2,
            "unclassified": 0})
        self.assertEqual(report["false_positive_extra_count"], 0)

    def test_classification_counts_disclosed(self):
        ok, report = self._diff(
            ("f1", "f2", "f3", "f4"),
            ("f1", "f2", "f3", "f4", "x1", "x2"),
            {"x1": {"class": "false_positive",
                    "rationale": "not a defect (synthetic)"},
             "x2": {"class": "judgement",
                    "rationale": "grade call",
                    "anchor_ref": "a2-severity-anchor-v1"}})
        self.assertTrue(ok, report)
        self.assertEqual(report["classification_counts"], {
            "missed": 0, "false_positive": 1, "judgement": 1,
            "unclassified": 0})
        self.assertEqual(report["extra_classification_counts"], {
            "missed": 0, "false_positive": 1, "judgement": 1,
            "unclassified": 0})
        self.assertEqual(report["false_positive_extra_count"], 1)

    def test_zero_baseline_zero_rerun_fails_closed(self):
        # Recall is undefined at baseline 0, never a vacuous
        # 100% pass; an adjudicator decides outside the harness.
        ok, report = self._diff((), ())
        self.assertFalse(ok, report)
        self.assertEqual(report["result"], "FAIL")
        self.assertIsNone(report["p0p1_baseline_recall_pct"])
        self.assertTrue(report["p0p1_baseline_recall_undefined"])
        self.assertFalse(
            report["checks"]["p0p1_baseline_recall_ge_80pct"])
        self.assertEqual(report["p0p1_counts"], {
            "baseline": 0, "rerun": 0, "intersection": 0,
            "union": 0, "missed": 0, "extra": 0})
        self.assertTrue(report["p0p1_small_denominator"])

    def test_zero_baseline_with_extras_fails_closed(self):
        ok, report = self._diff(
            (), ("x1",),
            {"x1": {"class": "judgement",
                    "rationale": "grade call",
                    "anchor_ref": "a2-severity-anchor-v1"}})
        self.assertFalse(ok, report)
        self.assertIsNone(report["p0p1_baseline_recall_pct"])
        self.assertTrue(report["p0p1_baseline_recall_undefined"])
        self.assertFalse(
            report["checks"]["p0p1_baseline_recall_ge_80pct"])
        self.assertEqual(report["p0p1_counts"]["extra"], 1)
        self.assertTrue(report["p0p1_small_denominator"])

    def test_three_of_four_still_fails(self):
        ok, report = self._diff(
            ("f1", "f2", "f3", "f4"), ("f1", "f2", "f3"),
            {"f4": "missed"})
        self.assertFalse(ok, report)
        self.assertEqual(report["p0p1_baseline_recall_pct"], 75.0)

    def test_large_denominator_boundary(self):
        base_keys = tuple(f"f{i}" for i in range(20))
        ok, report = self._diff(
            base_keys, base_keys[:16],
            {k: "missed" for k in base_keys[16:]})
        self.assertTrue(ok, report)  # 16/20 = 80% exactly
        self.assertEqual(report["p0p1_baseline_recall_pct"], 80.0)
        self.assertFalse(report["p0p1_small_denominator"])
        self.assertEqual(report["p0p1_counts"]["missed"], 4)


class MutationCanonicalTest(unittest.TestCase):
    def test_canonical_spellings(self):
        for raw in ("M1", "M01", "m-1", "MUT_001", "mutation 1",
                    " mut-01 "):
            self.assertEqual(br.canonical_mutation_id(raw), "M01",
                             raw)
        self.assertEqual(br.canonical_mutation_id("M100"), "M100")
        self.assertEqual(br.canonical_mutation_id("M0"), "M00")
        # Bare numbers carry no numeric-scheme prefix and are
        # not merged with each other.
        self.assertEqual(br.canonical_mutation_id("1"), "1")
        self.assertEqual(br.canonical_mutation_id("01"), "01")
        with self.assertRaises(br.BlindRerunError):
            br.canonical_mutation_id("M" + "9" * 20)
        self.assertEqual(br.canonical_mutation_id("foo_bar"),
                         "FOO-BAR")
        self.assertEqual(br.canonical_mutation_id("FOO-BAR"),
                         "FOO-BAR")

    def test_spelling_difference_is_not_a_set_difference(self):
        base = baseline()
        base["mutations"] = [{"id": "M1", "result": "KILLED"},
                             {"id": "M2", "result": "SURVIVED"}]
        rerun_rec = record()
        rerun_rec["mutations"] = [
            {"id": "M01", "result": "SURVIVED"},
            {"id": "mut_002", "result": "SURVIVED"}]
        ok, report = br.diff_records(
            base, br.freeze(rerun_rec, now=NOW), "operator-seq2",
            {}, now=NOW + timedelta(hours=1))
        self.assertTrue(ok, report)
        self.assertEqual(report["mutation_diff"]["only_baseline"],
                         [])
        self.assertEqual(report["mutation_diff"]["only_rerun"], [])
        self.assertEqual(report["mutation_diff"]["result_changed"],
                         ["M01"])
        self.assertEqual(
            report["mutation_id_canonicalisation"]["rerun"],
            {"mut_002": "M02"})

    def test_canonical_collision_in_one_record_refused(self):
        rec = record()
        rec["mutations"] = [{"id": "M1", "result": "KILLED"},
                            {"id": "M01", "result": "SURVIVED"}]
        with self.assertRaises(br.BlindRerunError):
            br.freeze(rec, now=NOW)
        rec["mutations"] = [{"id": "foo_bar", "result": "KILLED"},
                            {"id": "FOO-BAR", "result": "SURVIVED"}]
        with self.assertRaises(br.BlindRerunError):
            br.freeze(rec, now=NOW)


if __name__ == "__main__":
    unittest.main()

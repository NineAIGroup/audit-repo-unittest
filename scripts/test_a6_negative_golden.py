#!/usr/bin/env python3
"""NIN-880 A6: negative-list + golden-file tests for the toolkit.

Each negative case starts from a passing bundle (positive control
asserted first), breaks exactly one thing, and asserts the failure
is for the stated reason -- not merely that something raised.
Existing coverage this complements (do not duplicate):
test_checkpoint_gate.py already covers tampered hash, self-review,
missing checklist item, reversed checkpoints, review-before-end;
this file pins the A6 list as one named suite, adds the same-name
evidence swap and unknown-schema-major rejection, and adds
golden-file key-structure tests for the report/dashboard skeletons.

Golden regeneration: if a skeleton legitimately gains/loses a key,
update the GOLDEN_* lists below in the same PR and say why in the
PR body; a silent golden change is exactly what this test exists
to catch.

Run: python3 -m unittest discover -s scripts -p 'test_*.py'
"""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import checkpoint_gate as cg
import coverage_gate
import report_pack
import self_audit_pack
from test_checkpoint_gate import AUTHOR, passing_bundle

TOOLKIT = Path(__file__).resolve().parents[1]

GOLDEN_REPORT_SKELETON_KEYS = [
    "schema_version", "generated_at", "repo", "audit_sequence",
    "snapshot_kind", "audit", "verdict", "metrics", "coverage",
    "test_quality", "mutations", "findings", "owner_decisions",
    "suggestions", "inventory_summary", "history", "pstack_skills",
    "openspec", "agent_communication", "checkpoints",
    "same_vendor_reviewer_caveat", "limits", "evidence_index",
]
GOLDEN_SUMMARY_SKELETON_KEYS = [
    "schema_version", "snapshot", "verdict", "score_derivation",
    "categories", "dashboard", "checks", "findings", "actions",
    "gate", "devops_sufficiency", "evidence_pointers", "trend",
]
GOLDEN_DASHBOARD_KEYS = [
    "schema_version", "repo", "commit", "audit_id",
    "audit_sequence", "snapshot_kind", "report_date", "verdict",
    "verdict_app_only", "overall_score_100", "overall_score_10",
    "suite_quality_score_100", "gate_readiness_status",
    "gate_ready", "suite_fit_to_gate", "tests_defined",
    "tests_executed", "tests_passed", "tests_failed",
    "tests_skipped", "pass_rate_pct", "baseline_runs",
    "flaky_runs_observed", "duration_seconds_median",
    "warnings_per_run", "coverage_pct",
    "coverage_statements_total", "coverage_statements_missed",
    "coverage_excluded_lines", "coverage_scope",
    "mutations_sampled", "mutations_killed", "mutations_survived",
    "kill_rate_pct", "behaviours_total",
    "behaviours_with_no_test", "findings_p0", "findings_p1",
    "findings_p2", "categories_pass", "categories_warn",
    "categories_fail", "score_baseline_stability_pct",
    "score_mutation_guarding_pct", "score_coverage_pct",
    "score_test_quality_pct",
    "score_documentation_gate_honesty_pct",
    "score_maintainability_warnings_pct", "python_used",
    "python_target", "ci_workflow_present", "coveragerc_present",
    "env_example_present",
]


class A6NegativeTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.data = passing_bundle(self.root)
        errors, computed = cg.validate_bundle(
            self.data, self.root, require_complete=True)
        self.assertEqual(errors, [])
        self.assertEqual(computed, {g: "PASS" for g in cg.GATES})

    def tearDown(self):
        self._tmp.cleanup()

    def test_1_tamper_one_evidence_byte_fails(self):
        ev = self.root / "cp-a-evidence.txt"
        ev.write_bytes(ev.read_bytes() + b"X")
        errors, computed = cg.validate_bundle(self.data, self.root)
        self.assertEqual(computed["CP-A"], "FAIL")
        self.assertTrue(any("hash mismatch" in e for e in errors), errors)

    def test_2_phase_order_swapped_fails(self):
        data = copy.deepcopy(self.data)
        data["phases"]["setup"]["started_at"] = "2026-01-01T00:30:00Z"
        cg.seal_ledger(data, "import", "a6-out-of-order")
        errors, _ = cg.validate_bundle(data, self.root)
        self.assertTrue(any("out of order" in e for e in errors), errors)

    def test_3_backdated_review_fails(self):
        data = copy.deepcopy(self.data)
        data["checkpoints"][1]["reviewed_at"] = "2026-01-01T02:30:00Z"
        cg.seal_ledger(data, "import", "a6-backdate")
        errors, computed = cg.validate_bundle(data, self.root)
        self.assertEqual(computed["CP-B"], "FAIL")
        self.assertTrue(any("before the gated phase ended" in e for e in errors), errors)

    def test_4_author_equals_reviewer_fails(self):
        data = copy.deepcopy(self.data)
        for entry in data["checkpoints"]:
            entry["reviewer_session"] = AUTHOR
        cg.seal_ledger(data, "import", "a6-self-review")
        errors, computed = cg.validate_bundle(data, self.root)
        self.assertEqual(set(computed.values()), {"FAIL"})
        self.assertTrue(any("self-review" in e for e in errors), errors)

    def test_5_missing_checklist_fails(self):
        data = copy.deepcopy(self.data)
        data["checkpoints"][2]["checklist"] = []
        cg.seal_ledger(data, "import", "a6-no-checklist")
        errors, computed = cg.validate_bundle(data, self.root)
        self.assertEqual(computed["CP-C"], "FAIL")
        self.assertTrue(any("checklist" in e for e in errors), errors)

    def test_6_same_name_evidence_swap_fails_then_restore_passes(self):
        ev = self.root / "cp-d-evidence.txt"
        original = ev.read_bytes()
        ev.write_text("different evidence, same filename\n")
        errors, computed = cg.validate_bundle(self.data, self.root)
        self.assertEqual(computed["CP-D"], "FAIL")
        self.assertTrue(any("hash mismatch" in e for e in errors), errors)
        ev.write_bytes(original)
        errors, computed = cg.validate_bundle(
            self.data, self.root, require_complete=True)
        self.assertEqual(errors, [])
        self.assertEqual(computed["CP-D"], "PASS")

    def test_7_unknown_schema_major_rejected(self):
        data = copy.deepcopy(self.data)
        data["schema_version"] = "checkpoint-gate/2.0"
        cg.seal_ledger(data, "import", "a6-schema-major")
        errors, _ = cg.validate_bundle(data, self.root)
        self.assertTrue(any("schema_version" in e for e in errors), errors)
        raw = json.loads((TOOLKIT / "templates" / "examples" / "raw.json").read_text())
        raw["schema_version"] = "2.0"
        self.assertTrue(any("schema_version" in e for e in report_pack.validate_report(raw)))
        summary = json.loads((TOOLKIT / "templates" / "examples" / "audit-summary.json").read_text())
        summary["schema_version"] = "audit-summary/2.0"
        self.assertTrue(any("schema_version" in e for e in report_pack.validate_summary(summary)))


class A6GoldenTest(unittest.TestCase):
    def test_report_skeleton_keys_golden(self):
        data = json.loads((TOOLKIT / "templates" / "report-skeleton.json").read_text())
        self.assertEqual(list(data), GOLDEN_REPORT_SKELETON_KEYS)

    def test_summary_skeleton_and_dashboard_keys_golden(self):
        data = json.loads((TOOLKIT / "templates" / "audit-summary-skeleton.json").read_text())
        self.assertEqual(list(data), GOLDEN_SUMMARY_SKELETON_KEYS)
        self.assertEqual(list(data["dashboard"]), GOLDEN_DASHBOARD_KEYS)


class A6CoverageGateTest(unittest.TestCase):
    REPORT = {"files": {
        "scripts/checkpoint_gate.py": {"summary": {"percent_covered": 91.0}},
        "scripts/report_pack.py": {"summary": {"percent_covered": 74.9}},
    }}

    def test_below_floor_fails(self):
        ok, lines = coverage_gate.evaluate(
            self.REPORT,
            ["scripts/checkpoint_gate.py", "scripts/report_pack.py"], 75)
        self.assertFalse(ok)
        self.assertTrue(any("FAIL scripts/report_pack.py" in ln for ln in lines), lines)

    def test_at_floor_passes_and_missing_file_fails(self):
        ok, _ = coverage_gate.evaluate(self.REPORT, ["scripts/checkpoint_gate.py"], 91)
        self.assertTrue(ok)
        ok, lines = coverage_gate.evaluate(self.REPORT, ["scripts/not_measured.py"], 1)
        self.assertFalse(ok)
        self.assertTrue(any("not in coverage report" in ln for ln in lines), lines)


class A6SelfAuditPackTest(unittest.TestCase):
    def test_manifest_deterministic_and_tamper_changes_hash(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.txt").write_text("alpha\n")
            (root / "sub").mkdir()
            (root / "sub" / "b.txt").write_text("beta\n")
            out = root / "self-audit-manifest.json"
            manifest, digest1 = self_audit_pack.write_manifest(root, out)
            self.assertEqual(manifest["file_count"], 2)
            self.assertEqual([f["path"] for f in manifest["files"]], ["a.txt", "sub/b.txt"])
            _, digest2 = self_audit_pack.write_manifest(root, out)
            self.assertEqual(digest1, digest2)
            (root / "a.txt").write_text("alpha tampered\n")
            _, digest3 = self_audit_pack.write_manifest(root, out)
            self.assertNotEqual(digest1, digest3)


if __name__ == "__main__":
    unittest.main()

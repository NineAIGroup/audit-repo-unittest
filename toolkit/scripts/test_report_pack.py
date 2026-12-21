#!/usr/bin/env python3
"""Tests for report_pack.py. Run: python3 -m unittest toolkit/scripts/test_report_pack.py"""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import report_pack

TOOLKIT = Path(__file__).resolve().parents[1]
EXAMPLE = TOOLKIT / "templates" / "examples" / "report.json"
SKELETON = TOOLKIT / "templates" / "report-skeleton.json"


def load_example():
    return json.loads(EXAMPLE.read_text())


class ValidateTest(unittest.TestCase):
    def test_example_validates_clean(self):
        self.assertEqual(report_pack.validate_report(load_example()), [])

    def test_formula_tamper_fails(self):
        d = load_example()
        d["metrics"]["pass_rate_pct"] = 50.0
        errors = report_pack.validate_report(d)
        self.assertTrue(any("pass_rate_pct" in e for e in errors), errors)

    def test_absolute_path_fails(self):
        d = load_example()
        d["limits"] = ["see /Users/someone/secret.log"]
        errors = report_pack.validate_report(d)
        self.assertTrue(any("absolute local path" in e for e in errors), errors)

    def test_short_commit_hash_fails(self):
        d = load_example()
        d["repo"]["commit"] = "7d9af74"
        errors = report_pack.validate_report(d)
        self.assertTrue(any("repo.commit" in e for e in errors), errors)

    def test_raw_session_id_fails_redacted_passes(self):
        d = load_example()
        for c in d["checkpoints"]:
            if c.get("reviewer_session"):
                c["reviewer_session_raw_probe"] = c["reviewer_session"]
                c["reviewer_session"] = "ses_abcdefghijklmnop"
                break
        errors = report_pack.validate_report(d)
        self.assertTrue(any("raw session id" in e for e in errors), errors)
        d2 = load_example()
        for c in d2["checkpoints"]:
            if c.get("reviewer_session"):
                c["reviewer_session"] = "sha256:0123456789ab"
                break
        self.assertEqual(report_pack.validate_report(d2), [])

    def test_official_score_flag_fails(self):
        d = load_example()
        d["verdict"]["score_indicative"]["overall_is_official"] = True
        errors = report_pack.validate_report(d)
        self.assertTrue(any("is_official" in e for e in errors), errors)

    def test_enum_tamper_fails(self):
        d = load_example()
        d["verdict"]["label"] = "Excellent"
        errors = report_pack.validate_report(d)
        self.assertTrue(any("verdict.label" in e for e in errors), errors)

    def test_malformed_section_types_error_not_crash(self):
        for key, bad in [("repo", "x"), ("metrics", []),
                         ("findings", {"a": 1}), ("checkpoints", {"a": 1})]:
            d = load_example()
            d[key] = bad
            errors = report_pack.validate_report(d)
            self.assertTrue(any(key in e for e in errors), (key, errors))

    def test_schema_version_and_absolute_paths(self):
        d = load_example()
        d["schema_version"] = "9.9"
        d["limits"] = ["see /home/someone/secret.log",
                       r"see C:\Users\someone\secret.log",
                       "session ses_abcdefghijklmnop"]
        errors = report_pack.validate_report(d)
        self.assertTrue(any("schema_version" in e for e in errors), errors)
        self.assertTrue(any("absolute local path" in e for e in errors),
                        errors)
        self.assertTrue(any("raw session id" in e for e in errors), errors)

    def test_negative_counts_and_sampled_mismatch_fail(self):
        d = load_example()
        d["metrics"]["tests_passed"] = -5
        d["mutations"]["total_sampled"] = 1
        errors = report_pack.validate_report(d)
        self.assertTrue(any("non-negative" in e for e in errors), errors)
        self.assertTrue(any("total_sampled" in e for e in errors), errors)

    def test_skeleton_is_draft_and_fails(self):
        d = json.loads(SKELETON.read_text())
        errors = report_pack.validate_report(d)
        self.assertTrue(errors)


class PackTest(unittest.TestCase):
    def test_scaffold_and_pack_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "scaffolded"
            self.assertEqual(report_pack.scaffold(out), [])
            self.assertEqual(len(list((out / "mds").glob("*.md"))), 13)
            self.assertTrue((out / "json" / "report.json").is_file())
            again = report_pack.scaffold(out)
            self.assertTrue(any("non-empty" in e for e in again), again)
            packed = Path(td) / "packed"
            src_json = Path(td) / "report.json"
            src_json.write_text(EXAMPLE.read_text())
            self.assertEqual(report_pack.pack(out / "mds", src_json, packed), [])
            self.assertTrue((packed / "json" / "report.json").is_file())
            self.assertEqual(report_pack.validate_md_dir(packed / "mds"), [])
            refuse = report_pack.pack(out / "mds", src_json, packed)
            self.assertTrue(any("non-empty" in e for e in refuse), refuse)

    def test_pack_force_same_dir_and_stale_cleanup(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "scaffolded"
            self.assertEqual(report_pack.scaffold(out), [])
            (out / "mds" / "stale-extra.md").write_text("stale")
            src_json = out / "json" / "report.json"
            src_json.write_text(EXAMPLE.read_text())
            # Packing a deliverable onto itself with --force is a no-op
            # copy, not a SameFileError, and stale sections are removed.
            self.assertEqual(
                report_pack.pack(out / "mds", src_json, out, force=True), [])
            self.assertFalse((out / "mds" / "stale-extra.md").exists())
            not_a_dir = Path(td) / "afile"
            not_a_dir.write_text("x")
            errors = report_pack.scaffold(not_a_dir)
            self.assertTrue(any("not a directory" in e for e in errors),
                            errors)


if __name__ == "__main__":
    unittest.main()

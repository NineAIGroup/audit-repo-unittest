#!/usr/bin/env python3
"""Tests for report_pack.py. Run: python3 -m unittest scripts/test_report_pack.py"""
import contextlib
import copy
import io
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import checkpoint_gate
import report_pack

TOOLKIT = Path(__file__).resolve().parents[1]
EXAMPLE = TOOLKIT / "templates" / "examples" / "report.json"
EXAMPLE_RAW = TOOLKIT / "templates" / "examples" / "raw.json"
EXAMPLE_SUMMARY = TOOLKIT / "templates" / "examples" / "audit-summary.json"
SKELETON = TOOLKIT / "templates" / "report-skeleton.json"
SUMMARY_SKELETON = TOOLKIT / "templates" / "audit-summary-skeleton.json"
CHECKPOINT_SKELETON = (TOOLKIT / "templates"
                       / "checkpoint-bundle-skeleton.json")


def load_example():
    return json.loads(EXAMPLE.read_text())


def load_raw():
    return json.loads(EXAMPLE_RAW.read_text())


def load_summary():
    return json.loads(EXAMPLE_SUMMARY.read_text())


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


class SummaryTest(unittest.TestCase):
    def test_example_pair_validates_clean(self):
        self.assertEqual(report_pack.validate_report(load_raw()), [])
        self.assertEqual(report_pack.validate_summary(load_summary()), [])
        self.assertEqual(
            report_pack.validate_summary(load_summary(), raw=load_raw()), [])

    def test_revision_optional_other_extras_rejected(self):
        d = load_raw()
        self.assertIn("revision", d)
        d["surprise"] = {}
        errors = report_pack.validate_report(d)
        self.assertTrue(any("surprise" in e for e in errors), errors)
        d2 = load_example()
        d2["revision"] = "not-an-object"
        errors = report_pack.validate_report(d2)
        self.assertTrue(any("revision" in e for e in errors), errors)

    def test_malformed_summary_types_error_not_crash(self):
        for key, bad in [("snapshot", "x"), ("categories", {"a": 1}),
                         ("dashboard", []), ("checks", "x"),
                         ("gate", []), ("findings", {"a": 1})]:
            d = load_summary()
            d[key] = bad
            errors = report_pack.validate_summary(d, raw=load_raw())
            self.assertTrue(any(key in e for e in errors), (key, errors))
        self.assertTrue(report_pack.validate_summary("nope"))
        self.assertTrue(report_pack.validate_summary(None))

    def test_dashboard_nested_and_null_rejected(self):
        d = load_summary()
        d["dashboard"]["nested"] = {"a": 1}
        d["dashboard"]["nothing"] = None
        d["dashboard"]["overall_score_100"] = "80"
        errors = report_pack.validate_summary(d)
        self.assertTrue(any("dashboard.nested" in e for e in errors), errors)
        self.assertTrue(any("dashboard.nothing" in e for e in errors), errors)
        self.assertTrue(any("dashboard.overall_score_100" in e for e in errors), errors)

    def test_category_sum_and_status_mismatch_fail(self):
        d = load_summary()
        d["categories"][0]["points"] += 1
        errors = report_pack.validate_summary(d)
        self.assertTrue(any("overall_score_100" in e for e in errors), errors)
        d = load_summary()
        d["categories"][0]["status"] = "fail"
        errors = report_pack.validate_summary(d)
        self.assertTrue(any("status" in e for e in errors), errors)
        d = load_summary()
        d["categories"][0]["weight"] = 99
        errors = report_pack.validate_summary(d)
        self.assertTrue(any("weights sum" in e for e in errors), errors)

    def test_p0_cap_violation_fails(self):
        d = load_summary()
        self.assertTrue(any(f.get("priority") == "P0" for f in d["findings"]))
        d["verdict"]["gate_readiness_status"] = "ready"
        d["dashboard"]["gate_readiness_status"] = "ready"
        d["dashboard"]["gate_ready"] = True
        errors = report_pack.validate_summary(d)
        self.assertTrue(any("gate cap" in e for e in errors), errors)

    def test_cross_raw_summary_mismatch_fails(self):
        d = load_summary()
        d["dashboard"]["tests_passed"] = 1
        d["snapshot"]["repo"] = "someone/else"
        errors = report_pack.validate_summary(d, raw=load_raw())
        self.assertTrue(any("tests_passed" in e for e in errors), errors)
        self.assertTrue(any("snapshot.repo" in e for e in errors), errors)

    def test_summary_skeleton_is_draft_and_fails(self):
        d = json.loads(SUMMARY_SKELETON.read_text())
        self.assertTrue(report_pack.validate_summary(d))


class PackTest(unittest.TestCase):
    def test_scaffold_split_structure(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "scaffolded"
            self.assertEqual(report_pack.scaffold(out), [])
            self.assertTrue((out / "README.md").is_file())
            self.assertEqual(len(list((out / "mds").glob("*.md"))), 13)
            self.assertTrue((out / "json" / "raw.json").is_file())
            self.assertTrue((out / "json" / "audit-summary.json").is_file())
            self.assertFalse((out / "json" / "report.json").exists())
            # Md skeletons are link-clean; json skeletons fail as drafts.
            self.assertEqual(
                report_pack.validate_md_dir(out / "mds", report_root=out), [])
            self.assertTrue(report_pack.validate_report_dir(out))
            again = report_pack.scaffold(out)
            self.assertTrue(any("non-empty" in e for e in again), again)

    def test_pack_split_and_validate_dir(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "scaffolded"
            self.assertEqual(report_pack.scaffold(src), [])
            packed = Path(td) / "packed"
            errors = report_pack.pack(
                src / "mds", EXAMPLE_RAW, packed,
                summary_file=EXAMPLE_SUMMARY, readme_file=src / "README.md")
            self.assertEqual(errors, [])
            self.assertTrue((packed / "README.md").is_file())
            self.assertTrue((packed / "json" / "raw.json").is_file())
            self.assertTrue((packed / "json" / "audit-summary.json").is_file())
            self.assertEqual(report_pack.validate_report_dir(packed), [])
            refuse = report_pack.pack(
                src / "mds", EXAMPLE_RAW, packed,
                summary_file=EXAMPLE_SUMMARY, readme_file=src / "README.md")
            self.assertTrue(any("non-empty" in e for e in refuse), refuse)

    def test_pack_legacy_and_validate_dir(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "scaffolded"
            self.assertEqual(report_pack.scaffold(src), [])
            packed = Path(td) / "packed"
            self.assertEqual(report_pack.pack(src / "mds", EXAMPLE, packed), [])
            self.assertTrue((packed / "json" / "report.json").is_file())
            self.assertFalse((packed / "json" / "raw.json").exists())
            self.assertEqual(report_pack.validate_report(load_example()), [])
            self.assertEqual(report_pack.validate_report_dir(packed), [])

    def test_pack_force_same_dir_and_stale_cleanup(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "scaffolded"
            self.assertEqual(report_pack.scaffold(out), [])
            (out / "mds" / "stale-extra.md").write_text("stale")
            (out / "json" / "report.json").write_text("{}")
            (out / "json" / "raw.json").write_text(EXAMPLE_RAW.read_text())
            (out / "json" / "audit-summary.json").write_text(
                EXAMPLE_SUMMARY.read_text())
            # Packing a deliverable onto itself with --force is a no-op
            # copy, not a SameFileError, and stale files are removed.
            errors = report_pack.pack(
                out / "mds", out / "json" / "raw.json", out, force=True,
                summary_file=out / "json" / "audit-summary.json",
                readme_file=out / "README.md")
            self.assertEqual(errors, [])
            self.assertFalse((out / "mds" / "stale-extra.md").exists())
            self.assertFalse((out / "json" / "report.json").exists())
            self.assertEqual(report_pack.validate_report_dir(out), [])
            not_a_dir = Path(td) / "afile"
            not_a_dir.write_text("x")
            errors = report_pack.scaffold(not_a_dir)
            self.assertTrue(any("not a directory" in e for e in errors),
                            errors)

    def test_toc_plain_text_and_dead_link_anchor_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "scaffolded"
            self.assertEqual(report_pack.scaffold(out), [])
            toc = out / "mds" / "toc.md"
            toc.write_text(toc.read_text() + "\n- summaries.md plain entry\n")
            errors = report_pack.validate_md_dir(out / "mds", report_root=out)
            self.assertTrue(any("plain-text" in e for e in errors), errors)
            self.assertEqual(report_pack.scaffold(out, force=True), [])
            page = out / "mds" / "summaries.md"
            page.write_text(page.read_text()
                            + "\n[Missing](no-such-page.md) "
                              "[Bad anchor](findings.md#no-such-heading)\n")
            errors = report_pack.validate_md_dir(out / "mds", report_root=out)
            self.assertTrue(any("dead link" in e for e in errors), errors)
            self.assertTrue(any("dead anchor" in e for e in errors), errors)


class AdversarialNumericTest(unittest.TestCase):
    """Reviewer probes: malformed numbers error, never crash."""

    def test_coverage_module_string_and_list_leaves(self):
        for bad in ("5", [5], {"x": 1}, -1, 10 ** 400, math.inf, math.nan):
            d = load_raw()
            d["coverage"]["modules"][0]["statements"] = bad
            errors = report_pack.validate_report(d)
            self.assertTrue(any("coverage.modules" in e for e in errors),
                            (bad, errors))
            d = load_raw()
            d["coverage"]["modules"][0]["missed"] = bad
            self.assertTrue(report_pack.validate_report(d), bad)

    def test_huge_and_nonfinite_raw_numbers(self):
        for bad in (10 ** 400, math.inf, -math.inf, math.nan):
            d = load_raw()
            d["metrics"]["tests_passed"] = bad
            d["metrics"]["pass_rate_pct"] = bad
            self.assertTrue(report_pack.validate_report(d), bad)
            d = load_summary()
            d["verdict"]["overall_score_100"] = bad
            errors = report_pack.validate_summary(d, raw=load_raw())
            self.assertTrue(any("overall_score_100" in e for e in errors),
                            (bad, errors))
            d = load_summary()
            d["dashboard"]["overall_score_100"] = bad
            d["dashboard"]["coverage_pct"] = bad
            errors = report_pack.validate_summary(d, raw=load_raw())
            self.assertTrue(any("dashboard" in e for e in errors),
                            (bad, errors))
            d = load_summary()
            d["categories"][0]["points"] = bad
            self.assertTrue(report_pack.validate_summary(d), bad)


class GateCapOmissionTest(unittest.TestCase):
    def test_p0_omission_bypass_fails(self):
        # Reviewer probe: findings=[], documentation fixed, overall 87,
        # gate ready -- but raw still holds the P0.
        d = load_summary()
        d["findings"] = []
        for c in d["categories"]:
            if c["id"] == "documentation_gate_honesty":
                c["points"] = c["weight"]
                c["pct"] = 100.0
                c["status"] = "pass"
        total = sum(c["points"] for c in d["categories"])
        d["verdict"]["overall_score_100"] = total
        d["dashboard"]["overall_score_100"] = total
        d["dashboard"]["score_documentation_gate_honesty_pct"] = 100.0
        d["dashboard"]["categories_pass"] = 5
        d["dashboard"]["categories_fail"] = 0
        d["dashboard"]["findings_p0"] = 0
        d["dashboard"]["findings_p1"] = 0
        d["verdict"]["gate_readiness_status"] = "ready"
        d["dashboard"]["gate_readiness_status"] = "ready"
        d["dashboard"]["gate_ready"] = True
        errors = report_pack.validate_summary(d, raw=load_raw())
        self.assertTrue(any("gate cap" in e for e in errors), errors)
        self.assertTrue(any("findings P0 count" in e for e in errors), errors)

    def test_dashboard_core_keys_and_gate_consistency(self):
        for key in report_pack.DASHBOARD_REQUIRED_KEYS:
            d = load_summary()
            del d["dashboard"][key]
            errors = report_pack.validate_summary(d)
            self.assertTrue(any(key in e for e in errors), (key, errors))
        d = load_summary()  # not_ready but gate_ready true
        d["dashboard"]["gate_ready"] = True
        errors = report_pack.validate_summary(d)
        self.assertTrue(any("gate_ready" in e for e in errors), errors)
        d = load_summary()  # ready but gate_ready false (cap aside)
        d["findings"] = [f for f in d["findings"]
                         if f.get("priority") != "P0"]
        d["dashboard"]["findings_p0"] = 0
        for c in d["categories"]:
            if c["id"] == "documentation_gate_honesty":
                c["status"] = "warn"
        d["verdict"]["gate_readiness_status"] = "ready"
        d["dashboard"]["gate_readiness_status"] = "ready"
        d["dashboard"]["gate_ready"] = False
        errors = report_pack.validate_summary(d)
        self.assertTrue(any("inconsistent" in e for e in errors), errors)

    def test_warnings_and_label_app_only_cross_check(self):
        raw = load_raw()
        raw["metrics"]["warnings_per_run"] = 1342
        d = load_summary()
        d["dashboard"]["warnings_per_run"] = 0
        d["dashboard"]["verdict_app_only"] = "Weak"
        errors = report_pack.validate_summary(d, raw=raw)
        self.assertTrue(any("warnings_per_run" in e for e in errors), errors)
        self.assertTrue(any("verdict_app_only" in e for e in errors), errors)

    def test_checks_and_gate_rows_must_be_strings(self):
        d = load_summary()
        d["checks"]["passed"][0]["id"] = 7
        d["checks"]["failed"][0]["title"] = ["x"]
        d["gate"]["checks"][0]["threshold"] = 90
        errors = report_pack.validate_summary(d)
        self.assertTrue(any("checks.passed" in e for e in errors), errors)
        self.assertTrue(any("checks.failed" in e for e in errors), errors)
        self.assertTrue(any("gate.checks" in e for e in errors), errors)

    def test_skeleton_dashboard_keys_match_example(self):
        skel = json.loads(SUMMARY_SKELETON.read_text())
        self.assertEqual(sorted(skel["dashboard"]),
                         sorted(load_summary()["dashboard"]))
        self.assertEqual(len(skel["dashboard"]), 53)


class PackRoundTripTest(unittest.TestCase):
    def _scaffold(self, td):
        src = Path(td) / "src"
        self.assertEqual(report_pack.scaffold(src), [])
        return src

    def test_split_pack_without_readme_fails(self):
        with tempfile.TemporaryDirectory() as td:
            src = self._scaffold(td)
            packed = Path(td) / "packed"
            errors = report_pack.pack(src / "mds", EXAMPLE_RAW, packed,
                                      summary_file=EXAMPLE_SUMMARY)
            self.assertTrue(any("--readme" in e for e in errors), errors)
            self.assertFalse(packed.exists())

    def test_pack_dead_links_fail_and_leave_no_output(self):
        with tempfile.TemporaryDirectory() as td:
            src = self._scaffold(td)
            page = src / "mds" / "summaries.md"
            page.write_text(page.read_text()
                            + "\n[Nope](../json/nope.json)\n")
            packed = Path(td) / "packed"
            errors = report_pack.pack(
                src / "mds", EXAMPLE_RAW, packed,
                summary_file=EXAMPLE_SUMMARY, readme_file=src / "README.md")
            self.assertTrue(any("dead link" in e for e in errors), errors)
            self.assertFalse(packed.exists())
        with tempfile.TemporaryDirectory() as td:
            src = self._scaffold(td)
            readme = src / "README.md"
            readme.write_text(readme.read_text()
                              + "\n[Gone](mds/no-such.md)\n")
            packed = Path(td) / "packed"
            errors = report_pack.pack(
                src / "mds", EXAMPLE_RAW, packed,
                summary_file=EXAMPLE_SUMMARY, readme_file=readme)
            self.assertTrue(any("dead link" in e for e in errors), errors)
            self.assertFalse(packed.exists())

    def test_reference_html_links_and_tilde_fence(self):
        with tempfile.TemporaryDirectory() as td:
            src = self._scaffold(td)
            page = src / "mds" / "summaries.md"
            page.write_text(page.read_text() + (
                "\n[Findings][f] and [toc][] and "
                '<a href="mutations.md">Mutations</a>\n'
                "\n[f]: findings.md\n[toc]: toc.md\n"
                "\n~~~\n[not a link](missing.md)\n~~~\n"))
            self.assertEqual(
                report_pack.validate_md_dir(src / "mds", report_root=src),
                [])
            page.write_text(page.read_text().replace(
                "[f]: findings.md", "[f]: no-such.md"))
            errors = report_pack.validate_md_dir(src / "mds",
                                                 report_root=src)
            self.assertTrue(any("dead link" in e for e in errors), errors)


def gate_bundle(root, retrospective=False):
    """Sealed bundle, all formal PASS unless retrospective CP-C."""
    import hashlib
    data = checkpoint_gate.new_bundle("sha256:aaaaaaaaaaaa", "t")
    times = {"plan": ("2026-01-01T00:00:00Z",
                      "2026-01-01T01:00:00Z"),
             "setup": ("2026-01-01T02:00:00Z",
                       "2026-01-01T03:00:00Z"),
             "core": ("2026-01-01T04:00:00Z",
                      "2026-01-01T05:00:00Z"),
             "deliverable": ("2026-01-01T06:00:00Z",
                             "2026-01-01T07:00:00Z")}
    reviewed = {"CP-A": "2026-01-01T01:30:00Z",
                "CP-B": "2026-01-01T03:30:00Z",
                "CP-C": "2026-01-01T06:30:00Z" if retrospective
                        else "2026-01-01T05:30:00Z",
                "CP-D": "2026-01-01T07:30:00Z"}
    for phase, (a, b) in times.items():
        data["phases"][phase] = {"started_at": a, "ended_at": b}
    data["handback_at"] = "2026-01-01T08:00:00Z"
    for entry in data["checkpoints"]:
        gate = entry["gate"]
        ev = Path(root) / f"{gate.lower()}-evidence.txt"
        ev.write_text(gate + "\n")
        entry.update({
            "content_verdict": "PASS", "formal_verdict": "PASS",
            "reviewer_session": "sha256:bbbbbbbbbbbb",
            "reviewed_at": reviewed[gate],
            "evidence": [{"path": ev.name, "sha256": hashlib.sha256(
                ev.read_bytes()).hexdigest()}],
            "checklist": [{"id": c, "status": "pass"} for c in
                          checkpoint_gate.REQUIRED_CHECKS[gate]],
            "deviation": None})
    checkpoint_gate.seal_ledger(data, "import", "test")
    return data


def raw_with_formal_claims():
    d = load_raw()
    d["checkpoints"] = [
        {"gate": g, "result": "PASS", "content_result": "PASS",
         "formal_result": "PASS", "deviation": None,
         "reviewer_session": "sha256:bbbbbbbbbbbb",
         "date": "2026-01-01", "note": "gate"}
        for g in checkpoint_gate.GATES]
    return d


class CheckpointClaimTest(unittest.TestCase):
    def test_deviation_cannot_be_formal_pass(self):
        d = raw_with_formal_claims()
        d["checkpoints"][3]["deviation"] = "reviewed late"
        errors = report_pack.validate_report(d)
        self.assertTrue(any("deviation" in e for e in errors),
                        errors)

    def test_content_pass_formal_fail_is_honest(self):
        d = raw_with_formal_claims()
        c = d["checkpoints"][2]
        c["result"] = c["formal_result"] = "FAIL"
        self.assertEqual(report_pack.validate_report(d), [])

    def test_result_must_equal_formal_result(self):
        d = raw_with_formal_claims()
        d["checkpoints"][0]["result"] = "FAIL"
        errors = report_pack.validate_report(d)
        self.assertTrue(any("must equal" in e for e in errors),
                        errors)

    def _packed(self, td, bundle=None):
        src = Path(td) / "src"
        self.assertEqual(report_pack.scaffold(src), [])
        raw = Path(td) / "raw.json"
        raw.write_text(json.dumps(raw_with_formal_claims()))
        packed = Path(td) / "packed"
        bundle_file = None
        if bundle is not None:
            # Evidence resolves against the packed report root, so
            # write evidence there first via a staging root.
            ev_root = Path(td) / "evidence-root"
            ev_root.mkdir(parents=True)
            data = gate_bundle(ev_root, retrospective=bundle)
            bundle_file = Path(td) / "bundle.json"
            bundle_file.write_text(json.dumps(data))
        errors = report_pack.pack(
            src / "mds", raw, packed, force=True,
            summary_file=EXAMPLE_SUMMARY,
            readme_file=src / "README.md",
            checkpoint_bundle=bundle_file,
            checkpoint_evidence_root=(Path(td) / "evidence-root")
            if bundle is not None else None)
        return packed, errors

    def test_formal_pass_without_bundle_fails_pack(self):
        with tempfile.TemporaryDirectory() as td:
            _, errors = self._packed(td, bundle=None)
            self.assertTrue(any("checkpoint-bundle.json is missing"
                                in e for e in errors), errors)

    def test_formal_pass_with_valid_bundle_packs(self):
        with tempfile.TemporaryDirectory() as td:
            packed, errors = self._packed(td, bundle=False)
            self.assertEqual(errors, [])
            self.assertTrue(
                (packed / "json" / "checkpoint-bundle.json")
                .is_file())
            self.assertEqual(
                report_pack.validate_report_dir(packed), [])

    def test_retrospective_bundle_blocks_formal_pass_claim(self):
        with tempfile.TemporaryDirectory() as td:
            _, errors = self._packed(td, bundle=True)
            self.assertTrue(any("retrospective" in e
                                or "recomputes to" in e
                                for e in errors), errors)

    def _scaffolded_filled(self, td, raw):
        """Scaffold (skeleton bundle included), then fill raw +
        summary with a complete report; return the report dir."""
        out = Path(td) / "report"
        self.assertEqual(report_pack.scaffold(out), [])
        self.assertTrue(
            (out / "json" / "checkpoint-bundle.json").is_file())
        (out / "json" / "raw.json").write_text(json.dumps(raw))
        (out / "json" / "audit-summary.json").write_text(
            EXAMPLE_SUMMARY.read_text())
        return out

    def test_scaffold_skeleton_legacy_result_only_validates(self):
        # NIN-865: scaffold copies the unsealed skeleton bundle in;
        # a legacy result-only report (example raw checkpoints
        # carry only result) makes no formal claim and must
        # validate without hand-deleting the skeleton.
        with tempfile.TemporaryDirectory() as td:
            out = self._scaffolded_filled(td, load_raw())
            self.assertEqual(report_pack.validate_report_dir(out), [])

    def test_scaffold_skeleton_with_formal_claim_fails(self):
        # The skeleton must not launder a formal claim: one
        # actionable error, not ledger/cross-check noise. The
        # field-presence check applies whatever the formal
        # verdict (PASS/FAIL/PENDING), and the init guidance
        # must be the full runnable form: bundle path and
        # --author-session are both required by the CLI.
        for verdict in ("PASS", "FAIL", "PENDING"):
            raw = raw_with_formal_claims()
            for c in raw["checkpoints"]:
                c["result"] = c["content_result"] = verdict
                c["formal_result"] = verdict
            with tempfile.TemporaryDirectory() as td:
                out = self._scaffolded_filled(td, raw)
                errors = report_pack.validate_report_dir(out)
                self.assertEqual(len(errors), 1, (verdict, errors))
                self.assertIn("unsealed scaffold skeleton",
                              errors[0])
                self.assertIn(
                    "checkpoint_gate.py init "
                    "json/checkpoint-bundle.json "
                    "--author-session sha256:<12 hex> --force",
                    errors[0])

    def test_edited_or_malformed_bundle_not_waved_through(self):
        # Only the pristine skeleton is "no claim". Editing it
        # (real audit_id, still unsealed) or replacing it with a
        # malformed bundle validates normally and fails, even for
        # a legacy result-only report.
        skeleton = json.loads(CHECKPOINT_SKELETON.read_text())
        edited = dict(skeleton, audit_id="my-audit")
        for bundle in (edited, {"ledger": []}, ["not", "a", "dict"]):
            with tempfile.TemporaryDirectory() as td:
                out = self._scaffolded_filled(td, load_raw())
                (out / "json" / "checkpoint-bundle.json").write_text(
                    json.dumps(bundle))
                errors = report_pack.validate_report_dir(out)
                self.assertTrue(
                    any("checkpoint bundle" in e for e in errors),
                    (bundle, errors))

    def test_checkpoint_skeleton_template_matches_detection(self):
        # Detection is an exact match on the constructed skeleton;
        # pin the shipped template to it so the two cannot drift.
        self.assertEqual(
            json.loads(CHECKPOINT_SKELETON.read_text()),
            checkpoint_gate.skeleton_bundle("sha256:000000000000",
                                            "example-audit"))


class CheckpointMustFixTest(unittest.TestCase):
    """NIN-868: schema fields, evidence guard, enforcement."""

    def _pack_with_bundle(self, td, mutate=None, evidence_root=True,
                          bundle_in_json=False):
        src = Path(td) / "src"
        self.assertEqual(report_pack.scaffold(src), [])
        raw = Path(td) / "raw.json"
        raw.write_text(json.dumps(raw_with_formal_claims()))
        ev_root = Path(td) / "evidence-root"
        ev_root.mkdir(parents=True)
        data = gate_bundle(ev_root)
        if mutate:
            mutate(data, ev_root)
        if bundle_in_json:
            (ev_root / "json").mkdir()
            bundle_file = ev_root / "json" / "checkpoint-bundle.json"
        else:
            bundle_file = Path(td) / "bundle.json"
        bundle_file.write_text(json.dumps(data))
        packed = Path(td) / "packed"
        errors = report_pack.pack(
            src / "mds", raw, packed, force=True,
            summary_file=EXAMPLE_SUMMARY,
            readme_file=src / "README.md",
            checkpoint_bundle=bundle_file,
            checkpoint_evidence_root=ev_root if evidence_root
            else None)
        return packed, errors

    def test_schema_checkpoint_fields_match_skeleton(self):
        schema = json.loads(
            (TOOLKIT / "templates" / "report.schema.json")
            .read_text())
        checkpoint = schema["$defs"]["checkpoint"]
        history = schema["$defs"]["history_row"]
        for field in ("content_result", "formal_result",
                      "deviation"):
            self.assertIn(field, checkpoint["properties"])
            self.assertNotIn(field, history["properties"])
        # Null handling aligns with validate_report: content/formal
        # reject null, deviation may be null.
        for field in ("content_result", "formal_result"):
            self.assertNotIn(
                None, checkpoint["properties"][field]["enum"])
        self.assertIn(
            "null", checkpoint["properties"]["deviation"]["type"])
        self.assertNotIn(None, checkpoint["properties"]["gate"]
                         ["enum"])
        # Skeleton and example checkpoints conform to the def:
        # no unknown keys, enum/type-valid values.
        skeleton = json.loads(SKELETON.read_text())
        for entry in skeleton["checkpoints"] \
                + load_raw()["checkpoints"] \
                + load_example()["checkpoints"]:
            self.assertLessEqual(set(entry),
                                 set(checkpoint["properties"]))
            for field, spec in checkpoint["properties"].items():
                if field not in entry:
                    continue
                if "enum" in spec:
                    self.assertIn(entry[field], spec["enum"],
                                  (field, entry))
        for entry in skeleton["history"]:
            self.assertLessEqual(set(entry),
                                 set(history["properties"]))

    def test_unknown_duplicate_and_missing_gates_fail(self):
        d = raw_with_formal_claims()
        d["checkpoints"][0]["gate"] = "CP-Z"
        errors = report_pack.validate_report(d)
        self.assertTrue(any("gate invalid" in e for e in errors),
                        errors)
        d = raw_with_formal_claims()
        d["checkpoints"].append(dict(d["checkpoints"][0]))
        errors = report_pack.validate_report(d)
        self.assertTrue(any("more than once" in e for e in errors),
                        errors)
        d = raw_with_formal_claims()
        d["checkpoints"] = d["checkpoints"][:1]
        errors = report_pack.validate_report(d)
        self.assertTrue(any("CP-B" in e and "exactly once" in e
                            for e in errors), errors)
        d = raw_with_formal_claims()
        d["checkpoints"][0]["content_result"] = None
        errors = report_pack.validate_report(d)
        self.assertTrue(any("content_result invalid" in e
                            for e in errors), errors)

    def test_legacy_result_only_pass_still_validates(self):
        # Legacy PASS is an unverified historical record (docs),
        # not a formal claim: no bundle or completeness demand.
        d = load_raw()
        d["checkpoints"] = d["checkpoints"][:1]
        self.assertEqual(report_pack.validate_report(d), [])

    def test_pack_evidence_overwrite_refused(self):
        for rel in ("json/raw.json", "./json/raw.json",
                    "JSON/RAW.JSON", "README.md", "mds/toc.md",
                    "json/checkpoint-bundle.json", "mds"):
            with tempfile.TemporaryDirectory() as td:
                def mutate(data, ev_root, rel=rel):
                    data["checkpoints"][0]["evidence"][0][
                        "path"] = rel
                    target = ev_root / rel
                    if not target.suffix:
                        target = target / "placeholder.txt"
                        data["checkpoints"][0]["evidence"][0][
                            "path"] = rel + "/placeholder.txt" \
                            if rel != "mds" else rel
                    target.parent.mkdir(parents=True,
                                        exist_ok=True)
                    target.write_text("overwrite attempt\n")
                packed, errors = self._pack_with_bundle(
                    td, mutate=mutate)
                self.assertTrue(
                    any("collides with a deliverable" in e
                        for e in errors), (rel, errors))
                self.assertFalse(packed.exists(), rel)

    def test_pack_evidence_duplicate_traversal_missing(self):
        with tempfile.TemporaryDirectory() as td:
            def dup(data, ev_root):
                data["checkpoints"][1]["evidence"][0]["path"] = \
                    "cp-a-evidence.txt"
            _, errors = self._pack_with_bundle(td, mutate=dup)
            self.assertTrue(any("more than once" in e
                                for e in errors), errors)
        with tempfile.TemporaryDirectory() as td:
            def traversal(data, ev_root):
                data["checkpoints"][0]["evidence"][0]["path"] = \
                    "../outside.txt"
            _, errors = self._pack_with_bundle(td,
                                               mutate=traversal)
            self.assertTrue(any("stay inside" in e
                                for e in errors), errors)
        with tempfile.TemporaryDirectory() as td:
            def missing(data, ev_root):
                data["checkpoints"][0]["evidence"][0]["path"] = \
                    "no-such-evidence.txt"
            packed, errors = self._pack_with_bundle(
                td, mutate=missing)
            self.assertTrue(any("evidence file missing" in e
                                for e in errors), errors)
            self.assertFalse(packed.exists())

    def test_pack_evidence_symlink_escape_refused(self):
        with tempfile.TemporaryDirectory() as td:
            outside = Path(td) / "outside.txt"
            outside.write_text("secret\n")

            def mutate(data, ev_root):
                link = ev_root / "cp-a-evidence.txt"
                link.unlink()
                link.symlink_to(outside)
            packed, errors = self._pack_with_bundle(td,
                                                    mutate=mutate)
            self.assertTrue(any("outside the evidence root" in e
                                for e in errors), errors)
            self.assertFalse(packed.exists())

    def test_malformed_bundle_errors_not_crashes(self):
        for bad in ("[]", '"x"', '{"checkpoints": {}}'):
            with tempfile.TemporaryDirectory() as td:
                src = Path(td) / "src"
                self.assertEqual(report_pack.scaffold(src), [])
                raw = Path(td) / "raw.json"
                raw.write_text(json.dumps(
                    raw_with_formal_claims()))
                bundle_file = Path(td) / "bundle.json"
                bundle_file.write_text(bad)
                packed = Path(td) / "packed"
                errors = report_pack.pack(
                    src / "mds", raw, packed, force=True,
                    summary_file=EXAMPLE_SUMMARY,
                    readme_file=src / "README.md",
                    checkpoint_bundle=bundle_file)
                self.assertTrue(errors, bad)
                self.assertFalse(packed.exists(), bad)
        # File mode: non-object raw / non-array checkpoints.
        with tempfile.TemporaryDirectory() as td:
            ev_root = Path(td) / "evidence-root"
            ev_root.mkdir()
            bundle_file = Path(td) / "bundle.json"
            bundle_file.write_text(json.dumps(
                gate_bundle(ev_root)))
            for bad_raw in ("[]", '"x"'):
                raw = Path(td) / "raw.json"
                raw.write_text(bad_raw)
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    code = report_pack.main(
                        ["validate", str(raw),
                         "--checkpoint-bundle", str(bundle_file)])
                self.assertEqual(code, 1, bad_raw)
            d = raw_with_formal_claims()
            d["checkpoints"] = 7
            raw = Path(td) / "raw.json"
            raw.write_text(json.dumps(d))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = report_pack.main(
                    ["validate", str(raw),
                     "--checkpoint-bundle", str(bundle_file)])
            self.assertEqual(code, 1)

    def test_file_mode_bundle_cross_checks_all_fields(self):
        with tempfile.TemporaryDirectory() as td:
            ev_root = Path(td) / "evidence-root"
            ev_root.mkdir()
            bundle_file = ev_root / "bundle.json"
            bundle_file.write_text(json.dumps(
                gate_bundle(ev_root)))

            def run(raw_data):
                raw = Path(td) / "raw.json"
                raw.write_text(json.dumps(raw_data))
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    code = report_pack.main(
                        ["validate", str(raw),
                         "--checkpoint-bundle", str(bundle_file)])
                return code, out.getvalue()

            code, _ = run(raw_with_formal_claims())
            self.assertEqual(code, 0)
            d = raw_with_formal_claims()
            d["checkpoints"][0]["content_result"] = "PENDING"
            code, text = run(d)
            self.assertEqual(code, 1)
            self.assertIn("content_result", text)
            d = raw_with_formal_claims()
            d["checkpoints"][0]["reviewer_session"] = \
                "sha256:cccccccccccc"
            code, text = run(d)
            self.assertEqual(code, 1)
            self.assertIn("reviewer_session", text)
            self.assertIn("!= bundle", text)
            # Deviation recorded only in the bundle must surface.
            data = json.loads(bundle_file.read_text())
            data["checkpoints"][0]["deviation"] = "reviewed late"
            bundle_file.write_text(json.dumps(data))
            code, text = run(raw_with_formal_claims())
            self.assertEqual(code, 1)
            self.assertIn("deviation", text)
            self.assertIn("!= bundle", text)

    def test_pack_evidence_root_defaults_above_json(self):
        with tempfile.TemporaryDirectory() as td:
            packed, errors = self._pack_with_bundle(
                td, evidence_root=False, bundle_in_json=True)
            self.assertEqual(errors, [])
            self.assertTrue((packed / "cp-a-evidence.txt")
                            .is_file())
            self.assertEqual(
                report_pack.validate_report_dir(packed), [])

    def test_force_repack_without_bundle_removes_evidence(self):
        with tempfile.TemporaryDirectory() as td:
            packed, errors = self._pack_with_bundle(td)
            self.assertEqual(errors, [])
            self.assertTrue((packed / "cp-a-evidence.txt")
                            .is_file())
            src = Path(td) / "src"
            errors = report_pack.pack(
                src / "mds", EXAMPLE_RAW, packed, force=True,
                summary_file=EXAMPLE_SUMMARY,
                readme_file=src / "README.md")
            self.assertEqual(errors, [])
            self.assertFalse(
                (packed / "json" / "checkpoint-bundle.json")
                .exists())
            for gate in checkpoint_gate.GATES:
                self.assertFalse(
                    (packed / f"{gate.lower()}-evidence.txt")
                    .exists(), gate)
            self.assertEqual(
                report_pack.validate_report_dir(packed), [])

    def test_bundle_skeleton_format_matches_gate(self):
        # Independent format source: the shipped skeleton must
        # keep matching the gate bundle shape, so test helpers
        # sealing via internals cannot hide format drift.
        skeleton = json.loads(
            (TOOLKIT / "templates"
             / "checkpoint-bundle-skeleton.json").read_text())
        fresh = checkpoint_gate.new_bundle(
            "sha256:aaaaaaaaaaaa", "t")
        self.assertEqual(sorted(skeleton), sorted(fresh))
        self.assertEqual(
            [sorted(c) for c in skeleton["checkpoints"]],
            [sorted(c) for c in fresh["checkpoints"]])
        errors, computed = checkpoint_gate.validate_bundle(
            skeleton, TOOLKIT)
        self.assertEqual(
            computed, {g: "PENDING"
                       for g in checkpoint_gate.GATES})
        self.assertTrue(all("ledger" in e for e in errors),
                        errors)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Tests for evidence_pack.py (NIN-885 A11). The negative cases
are the point: remove one piece of evidence and validation must
fail naming it; delete the experiment folder and the pack must
still recompute its headline numbers."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evidence_pack


def write(root, rel, content):
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content if isinstance(content, str)
                    else json.dumps(content))
    return rel


def build_pack(base):
    """A complete pack under base/pack, sealed. Returns pack."""
    pack = Path(base) / "pack"
    pack.mkdir(parents=True)
    write(pack, "json/raw.json", {
        "metrics": {"tests_total_defined": 10,
                    "tests_executed": 10, "tests_passed": 9,
                    "tests_failed": 0, "tests_skipped": 1},
        "mutations": {"total_sampled": 3, "killed": 2,
                      "survived": 1},
        "coverage": {"coverage_pct": 90.0},
        "findings": [{"id": "F1"}, {"id": "F2"}],
    })
    write(pack, "json/checkpoint-bundle.json", {"checkpoints": []})
    write(pack, "json/anchor-receipt.json",
          {"proof_level": "L1", "bundle_sha256": "ab" * 32,
           "anchors": [{"backend": "command"}], "deviations": []})
    write(pack, "evidence/baseline.log", "9 passed, 1 skipped\n")
    write(pack, "evidence/baseline-results.json",
          {"tests_total_defined": 10, "tests_executed": 10,
           "tests_passed": 9, "tests_failed": 0,
           "tests_skipped": 1})
    write(pack, "evidence/coverage.json",
          {"totals": {"percent_covered": 90.0,
                      "num_statements": 100,
                      "missing_lines": 10}})
    write(pack, "evidence/mutation-config.json",
          {"mutants": [{"id": "M01"}, {"id": "M02"},
                       {"id": "M03"}]})
    for mutant, result in (("M01", "KILLED"), ("M02", "KILLED"),
                           ("M03", "SURVIVED")):
        write(pack, f"evidence/mutants/{mutant}.json",
              {"id": mutant, "result": result})
    write(pack, "evidence/probe.py", "print('probe')\n")
    write(pack, "evidence/probe.out", "probe\n")
    write(pack, "evidence/manifest-before.tsv", "a\tb\n")
    write(pack, "evidence/decisions.tsv", "D1\tkeep\n")
    declaration = {
        "categories": {
            "baseline_logs": ["evidence/baseline.log",
                              "evidence/baseline-results.json"],
            "coverage": ["evidence/coverage.json"],
            "mutation_config": ["evidence/mutation-config.json"],
            "mutation_results": ["evidence/mutants/M01.json",
                                 "evidence/mutants/M02.json",
                                 "evidence/mutants/M03.json"],
            "probe_scripts": ["evidence/probe.py"],
            "probe_outputs": ["evidence/probe.out"],
            "manifests": ["evidence/manifest-before.tsv"],
            "decision_snapshot": ["evidence/decisions.tsv"],
            "bundle": ["json/checkpoint-bundle.json"],
            "anchor_receipt": ["json/anchor-receipt.json"],
        },
        "headline_claims": [
            {"claim": "tests_total_defined", "value": 10,
             "evidence": ["evidence/baseline-results.json"]},
            {"claim": "tests_executed", "value": 10,
             "evidence": ["evidence/baseline-results.json"]},
            {"claim": "tests_passed", "value": 9,
             "evidence": ["evidence/baseline.log",
                          "evidence/baseline-results.json"]},
            {"claim": "tests_failed", "value": 0,
             "evidence": ["evidence/baseline-results.json"]},
            {"claim": "tests_skipped", "value": 1,
             "evidence": ["evidence/baseline-results.json"]},
            {"claim": "mutations_total", "value": 3,
             "evidence": ["evidence/mutation-config.json"]},
            {"claim": "mutations_killed", "value": 2,
             "evidence": ["evidence/mutants/M01.json",
                          "evidence/mutants/M02.json"]},
            {"claim": "mutations_survived", "value": 1,
             "evidence": ["evidence/mutants/M03.json"]},
            {"claim": "coverage_pct", "value": 90.0,
             "evidence": ["evidence/coverage.json"]},
            {"claim": "findings_count", "value": 2,
             "evidence": ["evidence/mutants/M03.json"]},
        ],
        "external_evidence": [
            {"issue_id": "NIN-878", "comment_id": "abc-123",
             "purpose": "anchor"}],
    }
    ok, errors = evidence_pack.seal(pack, declaration)
    assert ok, errors
    return pack


class EvidencePackTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.pack = build_pack(self.tmp.name)

    def reseal(self, mutate):
        manifest = json.loads(
            (self.pack / evidence_pack.MANIFEST_REL).read_text())
        mutate(manifest)
        (self.pack / evidence_pack.MANIFEST_REL).write_text(
            json.dumps(manifest))

    def test_complete_pack_validates_and_recomputes(self):
        ok, errors, numbers = evidence_pack.validate_pack(
            self.pack)
        self.assertTrue(ok, errors)
        self.assertEqual(numbers["tests_passed"], 9)
        self.assertEqual(numbers["mutations_killed"], 2)
        self.assertEqual(numbers["mutations_survived"], 1)
        self.assertEqual(numbers["coverage_pct"], 90.0)
        self.assertEqual(numbers["findings_count"], 2)

    def test_recompute_after_experiment_folder_deleted(self):
        experiment = Path(self.tmp.name) / "experiment"
        experiment.mkdir()
        (experiment / "scratch.txt").write_text("raw runs\n")
        shutil.rmtree(experiment)
        ok, errors, numbers = evidence_pack.validate_pack(
            self.pack)
        self.assertTrue(ok, errors)
        self.assertEqual(numbers["tests_total_defined"], 10)

    def test_removed_evidence_fails_naming_it(self):
        (self.pack / "evidence" / "coverage.json").unlink()
        ok, errors, _ = evidence_pack.validate_pack(self.pack)
        self.assertFalse(ok)
        self.assertTrue(any("coverage" in e
                            and "missing" in e for e in errors),
                        errors)

    def test_missing_category_fails_naming_it(self):
        self.reseal(lambda m: m["categories"].pop("probe_outputs"))
        ok, errors, _ = evidence_pack.validate_pack(self.pack)
        self.assertFalse(ok)
        self.assertTrue(any("probe_outputs" in e for e in errors),
                        errors)

    def test_missing_mutant_result_fails(self):
        (self.pack / "evidence" / "mutants" / "M02.json").unlink()
        self.reseal(lambda m: m["categories"]
                    ["mutation_results"].pop(1))
        ok, errors, _ = evidence_pack.validate_pack(self.pack)
        self.assertFalse(ok)
        self.assertTrue(any("M02" in e for e in errors), errors)

    def test_tampered_evidence_hash_mismatch(self):
        (self.pack / "evidence" / "baseline.log").write_text(
            "10 passed\n")
        ok, errors, _ = evidence_pack.validate_pack(self.pack)
        self.assertFalse(ok)
        self.assertTrue(any("hash mismatch" in e for e in errors),
                        errors)

    def test_headline_without_pointer_fails(self):
        self.reseal(lambda m: m.update(headline_claims=[
            c for c in m["headline_claims"]
            if c["claim"] != "tests_passed"]))
        ok, errors, _ = evidence_pack.validate_pack(self.pack)
        self.assertFalse(ok)
        self.assertTrue(any("tests_passed" in e
                            and "no headline_claim" in e
                            for e in errors), errors)

    def test_headline_value_disagreeing_with_evidence_fails(self):
        # Raw claims 9 passed; evidence sidecar (resealed with
        # matching hash) says 10. Recompute must catch it.
        write(self.pack, "evidence/baseline-results.json",
              {"tests_total_defined": 10, "tests_executed": 10,
               "tests_passed": 10, "tests_failed": 0,
               "tests_skipped": 0})
        import hashlib
        digest = hashlib.sha256(
            (self.pack / "evidence/baseline-results.json")
            .read_bytes()).hexdigest()

        def fix_hash(manifest):
            for entry in manifest["categories"]["baseline_logs"]:
                if entry["path"].endswith("baseline-results.json"):
                    entry["sha256"] = digest
        self.reseal(fix_hash)
        ok, errors, _ = evidence_pack.validate_pack(self.pack)
        self.assertFalse(ok)
        self.assertTrue(any("does not recompute" in e
                            for e in errors), errors)

    def test_unlisted_evidence_file_fails(self):
        write(self.pack, "evidence/extra.log", "surprise\n")
        ok, errors, _ = evidence_pack.validate_pack(self.pack)
        self.assertFalse(ok)
        self.assertTrue(any("unlisted evidence" in e
                            for e in errors), errors)

    def test_external_evidence_needs_stable_reference(self):
        self.reseal(lambda m: m.update(external_evidence=[
            {"url": "https://example.invalid/thing"}]))
        ok, errors, _ = evidence_pack.validate_pack(self.pack)
        self.assertFalse(ok)
        self.assertTrue(any("stable" in e for e in errors),
                        errors)

    def test_l0_anchor_receipt_is_incomplete(self):
        write(self.pack, "json/anchor-receipt.json",
              {"proof_level": "L0", "anchors": [],
               "deviations": ["push failed"]})
        import hashlib
        digest = hashlib.sha256(
            (self.pack / "json/anchor-receipt.json")
            .read_bytes()).hexdigest()
        self.reseal(lambda m: m["categories"]["anchor_receipt"]
                    [0].update(sha256=digest))
        ok, errors, _ = evidence_pack.validate_pack(self.pack)
        self.assertFalse(ok)
        self.assertTrue(any("not L1" in e for e in errors),
                        errors)

    def test_cli_validate_exit_codes(self):
        script = str(Path(__file__).parent / "evidence_pack.py")
        good = subprocess.run(
            [sys.executable, script, "validate",
             "--pack", str(self.pack)],
            capture_output=True, text=True)
        self.assertEqual(good.returncode, 0, good.stdout)
        self.assertIn("PASS", good.stdout)
        (self.pack / "evidence" / "probe.out").unlink()
        bad = subprocess.run(
            [sys.executable, script, "validate",
             "--pack", str(self.pack)],
            capture_output=True, text=True)
        self.assertEqual(bad.returncode, 1)
        self.assertIn("probe_outputs", bad.stdout)


if __name__ == "__main__":
    unittest.main()

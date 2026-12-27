"""A5b tests: sample full flow, mutation restore, rejection."""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_pytest_adapter as apa

REPO = Path(__file__).resolve().parent.parent
SAMPLE_CONFIG = REPO / "evals" / "sample" / "audit.yaml"


def make_project(tmp, calc="def add(a, b):\n    return a + b\n"):
    root = Path(tmp)
    (root / "calc.py").write_text(calc, encoding="utf-8")
    (root / "tests").mkdir()
    (root / "tests" / "test_calc.py").write_text(
        "from calc import add\n\n\n"
        "def test_add():\n    assert add(2, 3) == 5\n",
        encoding="utf-8")
    (root / "audit.yaml").write_text(
        "version: 1\nadapter: auto\nworking_dir: .\n"
        "test:\n  command: [python3, -m, pytest, -q]\n"
        "mutations:\n"
        "  - file: calc.py\n"
        "    find: \"return a + b\"\n"
        "    replace: \"return a - b\"\n",
        encoding="utf-8")
    return root


class SampleFlowTest(unittest.TestCase):
    def test_sample_inventory_baseline_pack_validate(self):
        adapter = apa.PytestAdapter(apa.load_config(SAMPLE_CONFIG))
        inventory = adapter.inventory()
        self.assertEqual(inventory["count"], 3)
        baseline = adapter.baseline()
        self.assertEqual(baseline["status"], "ok")
        self.assertEqual(baseline["counts"],
                         {"total": 3, "passed": 3,
                          "failed": 0, "skipped": 0})
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "pack"
            evidence = adapter.pack(out)
            self.assertEqual(evidence["baseline"]["status"], "ok")
            # coverage.py present in CI -> ok; absent locally ->
            # honest not_checked. Never a fabricated percentage.
            self.assertIn(evidence["coverage"]["status"],
                          ("ok", "not_checked"))
            if evidence["coverage"]["status"] == "ok":
                self.assertGreater(
                    evidence["coverage"]["num_statements"], 0)
            self.assertEqual(evidence["mutations"][0]["verdict"],
                             "killed")
            self.assertTrue(evidence["mutations"][0]["restored"])
            self.assertEqual(
                evidence["mutations"][0]["sha256_before"],
                evidence["mutations"][0]["sha256_after"])
            ok, problems = apa.validate_pack(out)
            self.assertTrue(ok, problems)

    def test_cli_pack_validate_exit_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = str(Path(tmp) / "pack")
            self.assertEqual(apa.main(
                ["pack", "--config", str(SAMPLE_CONFIG),
                 "--out", out]), 0)
            self.assertEqual(apa.main(["validate", out]), 0)


class MutationTest(unittest.TestCase):
    def test_restore_hash_proof_and_killed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_project(tmp)
            adapter = apa.PytestAdapter(
                apa.load_config(root / "audit.yaml"))
            self.assertEqual(adapter.baseline()["status"], "ok")
            result = adapter.mutate_one(adapter.config["_mutations"][0])
            self.assertEqual(result["verdict"], "killed")
            self.assertEqual(result["sha256_before"],
                             result["sha256_after"])
            self.assertEqual(
                hashlib.sha256(
                    (root / "calc.py").read_bytes()).hexdigest(),
                result["sha256_before"])

    def test_multiple_occurrences_rejected_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_project(
                tmp,
                calc="def add(a, b):\n    return a + b\n\n\n"
                     "def add2(a, b):\n    return a + b\n")
            adapter = apa.PytestAdapter(
                apa.load_config(root / "audit.yaml"))
            before = (root / "calc.py").read_bytes()
            with self.assertRaises(apa.MutationRejected):
                adapter.mutate_one(adapter.config["_mutations"][0])
            self.assertEqual((root / "calc.py").read_bytes(), before)

    def test_zero_occurrences_and_escape_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_project(tmp)
            adapter = apa.PytestAdapter(
                apa.load_config(root / "audit.yaml"))
            with self.assertRaises(apa.MutationRejected):
                adapter.mutate_one(
                    {"file": "calc.py", "find": "return a * b",
                     "replace": "return a / b"})
            with self.assertRaises(apa.MutationRejected):
                adapter.mutate_one(
                    {"file": "../outside.py", "find": "x",
                     "replace": "y"})


class CoverageParseTest(unittest.TestCase):
    def test_parse_coverage_json(self):
        parsed = apa.parse_coverage_json(json.dumps({"totals": {
            "percent_covered": 87.5, "covered_lines": 7,
            "num_statements": 8, "missing_lines": 1}}))
        self.assertEqual(parsed["percent_covered"], 87.5)
        self.assertIsNone(apa.parse_coverage_json("not json"))
        self.assertIsNone(apa.parse_coverage_json("{}"))


if __name__ == "__main__":
    unittest.main()

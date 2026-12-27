"""A10 tests: supported vs unsupported scope reports."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_discover as ad

REPO = Path(__file__).resolve().parent.parent


class DiscoverTest(unittest.TestCase):
    def test_supported_python_sample(self):
        report = ad.discover(REPO / "evals" / "sample")
        self.assertTrue(report["supported"])
        self.assertIn("python", report["stacks"])
        self.assertIn("pytest/unittest", report["adapters"])
        for dim in ad.DIMENSIONS:
            self.assertEqual(
                report["dimensions"][dim]["status"], "supported",
                dim)
            self.assertIn(
                report["dimensions"][dim]["confidence"],
                ("high", "medium"))

    def test_unsupported_repo_is_not_checked_not_confident(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "go.mod").write_text(
                "module example\n", encoding="utf-8")
            (root / "main.go").write_text(
                "package main\n", encoding="utf-8")
            report = ad.discover(root)
            self.assertFalse(report["supported"])
            self.assertEqual(report["stacks"], ["go"])
            self.assertEqual(report["adapters"], [])
            for dim in ad.DIMENSIONS:
                info = report["dimensions"][dim]
                self.assertEqual(info["status"], "not_checked")
                self.assertEqual(info["confidence"], "none")
                self.assertIn("audit.yaml", info["reason"])

    def test_generic_fallback_via_audit_yaml(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "go.mod").write_text(
                "module example\n", encoding="utf-8")
            (root / "audit.yaml").write_text(
                "version: 1\ntest:\n  command: [go, test, ./...]\n",
                encoding="utf-8")
            report = ad.discover(root)
            self.assertTrue(report["supported"])
            self.assertIn("generic", report["adapters"])
            self.assertEqual(
                report["dimensions"]["baseline"]["adapter"],
                "generic")
            # Generic does not mutate: still honest not_checked.
            self.assertEqual(
                report["dimensions"]["mutation"]["status"],
                "not_checked")

    def test_python_without_tests_not_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "pyproject.toml").write_text(
                "[project]\nname='x'\n", encoding="utf-8")
            report = ad.discover(root)
            self.assertFalse(report["supported"])
            for dim in ad.DIMENSIONS:
                self.assertEqual(
                    report["dimensions"][dim]["status"],
                    "not_checked")

    def test_missing_repo_and_cli(self):
        report = ad.discover("/nonexistent/path/xyz")
        self.assertFalse(report["supported"])
        self.assertEqual(ad.main(
            ["--repo", str(REPO / "evals" / "sample"),
             "--json"]), 0)
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(ad.main(["--repo", tmp]), 0)


if __name__ == "__main__":
    unittest.main()

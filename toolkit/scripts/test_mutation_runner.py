#!/usr/bin/env python3
"""Regression tests for mutation_runner prototype warnings.

Run: python3 -m unittest toolkit/scripts/test_mutation_runner.py
(or python3 toolkit/scripts/test_mutation_runner.py)
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mutation_runner import prototype_warnings


class PrototypeWarningsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.sandbox = Path(self._tmp.name)
        (self.sandbox / "tests").mkdir()
        (self.sandbox / "tests" / "test_calc.py").write_text("def test_ok():\n    assert True\n")
        (self.sandbox / "tests" / "test_prototype_calc.py").write_text(
            "def test_proto():\n    assert True\n")

    def tearDown(self):
        self._tmp.cleanup()

    def test_correct_exclusion_short_command_no_warning(self):
        # Regression: the appended --ignore=...prototype... entry must
        # not false-positive the command check on a short command.
        warnings = prototype_warnings(
            self.sandbox, ["pytest", "-q"],
            ["tests/test_prototype_calc.py"])
        self.assertEqual(warnings, [])

    def test_unrelated_exclusion_still_warns(self):
        # Regression: a non-empty but unrelated exclusion list must not
        # silence the collected-prototype scan.
        warnings = prototype_warnings(
            self.sandbox, ["pytest", "-q"], ["tests/test_nonexistent.py"])
        self.assertEqual(len(warnings), 1)
        self.assertIn("not covered by test_exclude_paths", warnings[0])
        self.assertIn("test_prototype_calc.py", warnings[0])

    def test_no_exclusion_warns(self):
        warnings = prototype_warnings(self.sandbox, ["pytest", "-q"], [])
        self.assertEqual(len(warnings), 1)
        self.assertIn("not covered by test_exclude_paths", warnings[0])

    def test_excluded_directory_covers_prototype(self):
        warnings = prototype_warnings(
            self.sandbox, ["pytest", "-q"], ["tests"])
        self.assertEqual(warnings, [])

    def test_command_naming_prototype_warns(self):
        warnings = prototype_warnings(
            self.sandbox,
            ["pytest", "-q", "tests/test_prototype_calc.py"], [])
        self.assertTrue(any("names a prototype-like path" in w
                            for w in warnings))

    def test_non_pytest_command_no_warning(self):
        warnings = prototype_warnings(
            self.sandbox, ["python3", "-m", "unittest"], [])
        self.assertEqual(warnings, [])


if __name__ == "__main__":
    unittest.main()

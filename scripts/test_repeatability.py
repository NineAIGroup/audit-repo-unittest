"""Tests for repeatability + cost accounting (A13+A14 / NIN-893)."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import repeatability as rep

PY = sys.executable
ROOT = Path(__file__).resolve().parent.parent


class RepeatTest(unittest.TestCase):
    def test_repeat_identical_headlines(self):
        record = rep.repeat(
            f"{PY} -c \"print('Ran 3 tests'); print('2 warnings')\"",
            runs=2, count_regexes={"tests": r"Ran (\d+) tests"},
            warnings_regex=r"(\d+) warnings")
        self.assertEqual(record["headline_counts"], {"tests": 3})
        self.assertTrue(record["identical_headlines"])
        self.assertFalse(record["flakiness"]["flaky"])
        self.assertEqual(record["warnings_trend"], [2, 2])

    def test_flaky_command_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            counter = Path(tmp) / "n"
            code = (f"import pathlib,sys; p=pathlib.Path({str(counter)!r});"
                    " n=int(p.read_text()) if p.exists() else 0;"
                    " p.write_text(str(n+1)); sys.exit(n % 2)")
            record = rep.repeat(f"{PY} -c \"{code}\"", runs=2)
        self.assertTrue(record["flakiness"]["flaky"])
        self.assertEqual(record["flakiness"]["flakiness_rate"], 0.5)

    def test_unparsed_counts_are_null_not_invented(self):
        record = rep.repeat(f"{PY} -c \"print('hello')\"", runs=1,
                            count_regexes={"tests": r"Ran (\d+)"})
        self.assertIsNone(record["headline_counts"]["tests"])
        self.assertEqual(
            record["results"][0]["parse_confidence"], "low")

    def test_compare_classifies_diffs(self):
        a = {"headline_counts": {"tests": 3, "passed": 3},
             "warnings_trend": [2]}
        b = {"headline_counts": {"tests": 3, "passed": 2},
             "warnings_trend": [5]}
        diff = rep.compare_runs(a, b)
        self.assertFalse(diff["identical"])
        classes = {d["metric"]: d["class"] for d in diff["changed"]}
        self.assertEqual(classes["passed"], "count_changed")
        self.assertEqual(classes["warnings"], "warnings_changed")
        same = rep.compare_runs(a, a)
        self.assertTrue(same["identical"])

    def test_ratchet_only_falls_and_budget_enforced(self):
        self.assertTrue(rep.check_ratchet(10, 8, 12)["ok"])
        self.assertFalse(rep.check_ratchet(10, 11)["ok"])
        self.assertFalse(rep.check_ratchet(13, 1, 12)["ok"])
        self.assertEqual(rep.check_ratchet(10, None)["status"],
                         "not_checked")


class FreshCloneAndCostTest(unittest.TestCase):
    def test_fresh_clone_of_this_repo(self):
        record = rep.fresh_clone(
            str(ROOT), f"{PY} scripts/auditctl.py --help")
        self.assertEqual(record["status"], "PASS", record)
        self.assertTrue(record["head"])

    def test_fresh_clone_broken_check_fails(self):
        record = rep.fresh_clone(str(ROOT), f"{PY} -c \"raise SystemExit(3)\"")
        self.assertEqual(record["status"], "FAIL")

    def test_cost_ledger_and_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = str(Path(tmp) / "cost.json")
            rep.cost_record(ledger, "plan", 12.5, agent="agent-a",
                            model="model-x", tokens=1000,
                            cost_usd=0.02)
            rep.cost_record(ledger, "core", 30)
            report = rep.cost_report(rep.load_ledger(ledger))
        self.assertIn("| plan | 12.5 | agent-a | model-x | 1000 |",
                      report)
        self.assertIn("not_checked", report)  # unpriced stage
        self.assertIn("42.5", report)  # total wall seconds

    def test_cli_repeat_and_compare_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_a, out_b = f"{tmp}/a.json", f"{tmp}/b.json"
            for out in (out_a, out_b):
                proc = subprocess.run(
                    [PY, str(ROOT / "scripts/repeatability.py"),
                     "repeat", "--runs", "2", "--cmd",
                     f"{PY} -c \"print('Ran 3 tests')\"",
                     "--count-regex", r"tests=Ran (\d+) tests",
                     "--out", out], capture_output=True, text=True)
                self.assertEqual(proc.returncode, 0, proc.stderr)
            proc = subprocess.run(
                [PY, str(ROOT / "scripts/repeatability.py"),
                 "compare", out_a, out_b],
                capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stdout)
            self.assertTrue(json.loads(proc.stdout)["identical"])


if __name__ == "__main__":
    unittest.main()

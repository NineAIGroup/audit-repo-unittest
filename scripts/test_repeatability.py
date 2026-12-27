"""Tests for repeatability + cost accounting (A13+A14 / NIN-893,
threshold + ledger rules NIN-901)."""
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
                            cost_usd=0.02, source="provider-billing",
                            work_seconds=10.0, wait_seconds=2.5)
            rep.cost_record(ledger, "core", 30)
            report = rep.cost_report(rep.load_ledger(ledger))
        self.assertIn("| plan | 12.5 | 10.0 | 2.5 | "
                      "provider-billing | agent-a | model-x | 1000 |",
                      report)
        self.assertIn("not_checked", report)  # unpriced stage
        self.assertIn("42.5", report)  # total wall seconds

    def test_cli_repeat_and_compare_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_a, out_b = f"{tmp}/a.json", f"{tmp}/b.json"
            for out in (out_a, out_b):
                proc = subprocess.run(
                    [PY, str(ROOT / "scripts/repeatability.py"),
                     "repeat", "--runs", "3", "--cmd",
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


def _result(exit_code=0, counts=None, per_test=None):
    return {"exit_code": exit_code,
            "counts": counts if counts is not None else {"tests": 3},
            "per_test": per_test or {}}


class ThresholdTest(unittest.TestCase):
    """NIN-901 pre-registered threshold: >=3 runs, identical
    headlines, observed-count wording, per-test flake list."""

    def test_three_identical_runs_pass_with_observed_wording(self):
        check = rep.evaluate_threshold([_result() for _ in range(3)])
        self.assertEqual(check["status"], "PASS")
        self.assertEqual(check["observed"], "0/3 observed")

    def test_fewer_than_three_runs_fails(self):
        check = rep.evaluate_threshold([_result(), _result()])
        self.assertEqual(check["status"], "FAIL")
        self.assertTrue(any(">= 3" in p for p in check["problems"]))

    def test_differing_headline_fails(self):
        results = [_result(), _result(),
                   _result(counts={"tests": 4})]
        check = rep.evaluate_threshold(results)
        self.assertEqual(check["status"], "FAIL")
        self.assertFalse(check["identical_headlines"])
        self.assertEqual(check["observed"], "1/3 observed")

    def test_per_test_flake_list_captures_differing_test(self):
        results = [
            _result(per_test={"test_a": "ok", "test_b": "ok"}),
            _result(per_test={"test_a": "FAIL", "test_b": "ok"}),
            _result(per_test={"test_a": "ok", "test_b": "ok"}),
        ]
        check = rep.evaluate_threshold(results)
        self.assertEqual(check["status"], "FAIL")
        self.assertEqual(
            check["per_test_flakes"],
            [{"test": "test_a", "outcomes": ["ok", "FAIL", "ok"]}])

    def test_missing_test_in_one_run_is_listed(self):
        results = [_result(per_test={"test_a": "ok"}),
                   _result(per_test={}),
                   _result(per_test={"test_a": "ok"})]
        flakes = rep.per_test_flakes(results)
        self.assertEqual(flakes[0]["outcomes"],
                         ["ok", "missing", "ok"])

    def test_repeat_record_carries_threshold_and_fingerprint(self):
        record = rep.repeat(
            f"{PY} -c \"print('test_a ... ok'); "
            "print('Ran 3 tests')\"",
            runs=3, count_regexes={"tests": r"Ran (\d+) tests"},
            per_test_regex=r"^(test_\w+) \.\.\. (\w+)$")
        self.assertEqual(record["threshold"]["min_runs"], 3)
        self.assertEqual(record["threshold_check"]["status"], "PASS")
        self.assertEqual(record["flakiness"]["observed"],
                         "0/3 observed")
        env = record["environment"]
        for key in ("python_version", "platform", "machine",
                    "repo_head", "schema"):
            self.assertIn(key, env)
        self.assertNotIn("not flaky", json.dumps(record))


class CostEnumSourceSplitTest(unittest.TestCase):
    """NIN-901 ledger: fixed stage enum, source recorded, wall
    split work/wait, no cost-per-finding anywhere."""

    def test_unknown_stage_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = str(Path(tmp) / "cost.json")
            with self.assertRaises(ValueError):
                rep.cost_record(ledger, "misc", 5)

    def test_work_wait_split_and_source_recorded(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = str(Path(tmp) / "cost.json")
            entry = rep.cost_record(
                ledger, "verify", work_seconds=8, wait_seconds=2,
                source="manual")
            self.assertEqual(entry["wall_seconds"], 10.0)
            self.assertEqual(entry["work_seconds"], 8.0)
            self.assertEqual(entry["wait_seconds"], 2.0)
            self.assertEqual(entry["source"], "manual")
            report = rep.cost_report(rep.load_ledger(ledger))
        self.assertIn("| verify | 10.0 | 8.0 | 2.0 | manual |",
                      report)
        self.assertNotIn("per finding", report)
        self.assertNotIn("per_finding", json.dumps(entry))

    def test_mismatched_split_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = str(Path(tmp) / "cost.json")
            with self.assertRaises(ValueError):
                rep.cost_record(ledger, "core", 99,
                                work_seconds=8, wait_seconds=2)

    def test_absent_source_and_split_are_not_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = str(Path(tmp) / "cost.json")
            entry = rep.cost_record(ledger, "core", 30)
        self.assertEqual(entry["source"], "not_checked")
        self.assertEqual(entry["work_seconds"], "not_checked")
        self.assertEqual(entry["wait_seconds"], "not_checked")


if __name__ == "__main__":
    unittest.main()

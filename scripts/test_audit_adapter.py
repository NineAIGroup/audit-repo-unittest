"""A5a tests: contract parsing, counts, low-confidence honesty."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_adapter as aa

REPO = Path(__file__).resolve().parent.parent


def write_config(tmp, body, files=None):
    root = Path(tmp)
    for name, content in (files or {}).items():
        (root / name).write_text(content, encoding="utf-8")
    config = root / "audit.yaml"
    config.write_text(body, encoding="utf-8")
    return config


class YamlSubsetTest(unittest.TestCase):
    def test_nested_lists_and_scalars(self):
        parsed = aa.parse_yaml(
            "version: 1\n"
            "env_allowlist: [PATH, LANG]\n"
            "test:\n"
            "  command:\n"
            "    - python3\n"
            "    - -m\n"
            "    - unittest\n"
            "mutations:\n"
            "  - file: calc.py\n"
            "    find: return a + b\n"
            "    replace: return a - b\n")
        self.assertEqual(parsed["version"], 1)
        self.assertEqual(parsed["env_allowlist"], ["PATH", "LANG"])
        self.assertEqual(parsed["test"]["command"],
                         ["python3", "-m", "unittest"])
        self.assertEqual(parsed["mutations"][0]["find"],
                         "return a + b")

    def test_rejects_tabs_and_anchors(self):
        with self.assertRaises(aa.ConfigError):
            aa.parse_yaml("test:\n\tcommand: [x]\n")
        with self.assertRaises(aa.ConfigError):
            aa.parse_yaml("test: &anchor\n  command: [x]\n")


class CountsParserTest(unittest.TestCase):
    def test_junit(self):
        counts = aa.parse_counts(
            "junit",
            '<testsuites><testsuite tests="5" failures="1" '
            'errors="1" skipped="1"/></testsuites>')
        self.assertEqual(counts, {"total": 5, "passed": 2,
                                  "failed": 2, "skipped": 1})

    def test_tap_and_plan_mismatch(self):
        self.assertEqual(
            aa.parse_counts("tap", "1..2\nok 1\nnot ok 2\n"),
            {"total": 2, "passed": 1, "failed": 1, "skipped": 0})
        self.assertIsNone(aa.parse_counts("tap", "1..3\nok 1\n"))

    def test_jsonlines_and_regex(self):
        self.assertEqual(
            aa.parse_counts(
                "jsonlines",
                '{"status": "passed"}\n{"status": "failed"}\n'),
            {"total": 2, "passed": 1, "failed": 1, "skipped": 0})
        self.assertEqual(
            aa.parse_counts(
                "regex", "ran 4 tests, 3 passed, 1 failed",
                r"ran (?P<total>\d+) tests, (?P<passed>\d+) "
                r"passed, (?P<failed>\d+) failed"),
            {"total": 4, "passed": 3, "failed": 1, "skipped": 0})

    def test_unparseable_is_none_not_fabricated(self):
        self.assertIsNone(aa.parse_counts("tap", "all good!\n"))
        self.assertIsNone(aa.parse_counts("junit", "not xml"))
        self.assertIsNone(aa.parse_counts("jsonlines", "hello"))


class GenericAdapterTest(unittest.TestCase):
    def test_sample_harness_inventory_baseline_pack(self):
        config = REPO / "evals" / "script-harness" / "audit.yaml"
        adapter = aa.GenericAdapter(aa.load_config(config))
        inventory = adapter.inventory()
        self.assertEqual(inventory["status"], "ok")
        self.assertEqual(inventory["count"], 3)
        baseline = adapter.baseline()
        self.assertEqual(baseline["status"], "ok")
        # Hand recount of run.sh TAP: 3 total, 2 ok, 1 skip.
        self.assertEqual(baseline["counts"],
                         {"total": 3, "passed": 2,
                          "failed": 0, "skipped": 1})
        self.assertEqual(baseline["confidence"], "high")
        self.assertTrue(baseline["artifacts"][0]["present"])
        self.assertEqual(len(baseline["artifacts"][0]["sha256"]), 64)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "pack"
            adapter.pack(out)
            ok, problems = aa.validate_pack(out)
            self.assertTrue(ok, problems)
            # Tamper: validate must fail.
            evidence = out / "evidence.json"
            data = json.loads(evidence.read_text(encoding="utf-8"))
            data["baseline"]["counts"]["passed"] = 999
            evidence.write_text(json.dumps(data), encoding="utf-8")
            ok, problems = aa.validate_pack(out)
            self.assertFalse(ok)
            self.assertTrue(any("hash mismatch" in p
                                for p in problems))

    def test_unparseable_counts_low_confidence_no_fake_numbers(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = write_config(tmp, (
                "version: 1\n"
                "test:\n"
                "  command: [sh, -c, \"echo looks fine\"]\n"
                "counts:\n"
                "  format: tap\n"
                "  source: stdout\n"))
            adapter = aa.GenericAdapter(aa.load_config(config))
            baseline = adapter.baseline()
            self.assertEqual(baseline["status"], "ok")  # exit 0
            self.assertIsNone(baseline["counts"])       # no invention
            self.assertEqual(baseline["confidence"], "low")

    def test_env_allowlist_excludes_secrets_from_child_and_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = write_config(tmp, (
                "version: 1\n"
                "env_allowlist: [PATH]\n"
                "test:\n"
                "  command: [sh, -c, \"echo secret=$MY_SECRET\"]\n"))
            adapter = aa.GenericAdapter(
                aa.load_config(config),
                environ={"PATH": "/usr/bin:/bin",
                         "MY_SECRET": "hunter2"})
            baseline = adapter.baseline()
            record = baseline["records"][-1]
            self.assertIn("secret=\n", record["stdout_tail"])
            self.assertNotIn("hunter2", json.dumps(baseline))

    def test_missing_list_tests_is_not_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = write_config(
                tmp, "test:\n  command: [echo, ok]\n")
            adapter = aa.GenericAdapter(aa.load_config(config))
            inventory = adapter.inventory()
            self.assertEqual(inventory["status"], "not_checked")
            self.assertIsNone(inventory["tests"])

    def test_config_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = write_config(tmp, "version: 1\n")
            with self.assertRaises(aa.ConfigError):
                aa.load_config(bad)
            bad2 = write_config(
                tmp, "test:\n  command: [true]\nbogus: 1\n")
            with self.assertRaises(aa.ConfigError):
                aa.load_config(bad2)

    def test_cli_pack_validate(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = str(Path(tmp) / "pack")
            config = str(REPO / "evals" / "script-harness"
                         / "audit.yaml")
            self.assertEqual(aa.main(
                ["pack", "--config", config, "--out", out]), 0)
            self.assertEqual(aa.main(["validate", out]), 0)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""NIN-904 follow-up: coverage for gated modules.

The 904 gate list added audit_pytest_adapter / coverage_gate /
self_audit_pack at the 80% floor; these tests exercise their
error paths, CLI mains, and runner branches so the floor is met
by measured coverage, not by lowering it.
"""
import copy
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_pytest_adapter as apa
import coverage_gate
import score_rubric
import self_audit_pack


def _config(root, **extra):
    cfg = {"_cwd": str(root), "_path": str(Path(root) / "audit.yaml"),
           "_timeout": 60, "_commands": {"test": None},
           "_mutations": [], "adapter": "unittest"}
    cfg.update(extra)
    return cfg


class CoverageGateMainTest(unittest.TestCase):
    def test_evaluate_bad_report_and_no_pct(self):
        ok, lines = coverage_gate.evaluate({}, ["a.py"], 80)
        self.assertFalse(ok)
        self.assertIn("no 'files'", lines[0])
        ok, lines = coverage_gate.evaluate(
            {"files": {"a.py": {"summary": {}}}}, ["a.py"], 80)
        self.assertFalse(ok)
        self.assertIn("no percent_covered", lines[0])
        ok, _ = coverage_gate.evaluate("nope", ["a.py"], 80)
        self.assertFalse(ok)

    def test_main_pass_fail_and_unreadable(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "coverage.json"
            report.write_text(json.dumps({"files": {
                "a.py": {"summary": {"percent_covered": 91.0}}}}))
            out = io.StringIO()
            with redirect_stdout(out):
                rc = coverage_gate.main(
                    [str(report), "--min", "80", "--target", "90",
                     "--require-if-present", "absent.py", "a.py"])
            self.assertEqual(rc, 0)
            self.assertIn("PASS a.py", out.getvalue())
            self.assertIn("SKIP-ABSENT", out.getvalue())
            with redirect_stdout(io.StringIO()):
                rc = coverage_gate.main(
                    [str(report), "--min", "95", "a.py"])
            self.assertEqual(rc, 1)
            with redirect_stdout(io.StringIO()):
                rc = coverage_gate.main(
                    [str(Path(tmp) / "nope.json"),
                     "--min", "80", "a.py"])
            self.assertEqual(rc, 1)
            report.write_text("{bad json")
            with redirect_stdout(io.StringIO()):
                rc = coverage_gate.main(
                    [str(report), "--min", "80", "a.py"])
            self.assertEqual(rc, 1)

    def test_warn_direct_invocation(self):
        err = io.StringIO()
        with mock.patch.dict(os.environ, {}, clear=True), \
                redirect_stderr(err):
            coverage_gate._warn_direct_invocation()
        self.assertIn("WARNING", err.getvalue())
        err = io.StringIO()
        with mock.patch.dict(os.environ,
                             {"AUDITCTL_WRAPPED": "1"}), \
                redirect_stderr(err):
            coverage_gate._warn_direct_invocation()
            self_audit_pack._warn_direct_invocation()
            apa._warn_direct_invocation()
        self.assertEqual(err.getvalue(), "")


class SelfAuditMainTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "a.py").write_text("x = 1\n")
        (self.root / ".git").mkdir()
        (self.root / ".git" / "config").write_text("secret-ish\n")
        (self.root / "b.pyc").write_bytes(b"\x00")
        (self.root / "coverage.json").write_text("{}")
        try:
            os.symlink(self.root / "a.py", self.root / "link.py")
        except OSError:
            pass

    def tearDown(self):
        self._tmp.cleanup()

    def test_excludes_and_main_write_verify(self):
        manifest = self.root / "self-audit-manifest.json"
        out = io.StringIO()
        with redirect_stdout(out):
            rc = self_audit_pack.main(
                ["--root", str(self.root), "--out", str(manifest)])
        self.assertEqual(rc, 0)
        data = json.loads(manifest.read_text())
        paths = [f["path"] for f in data["files"]]
        self.assertEqual(paths, ["a.py"])
        with redirect_stdout(io.StringIO()):
            rc = self_audit_pack.main(
                ["--root", str(self.root),
                 "--verify", str(manifest)])
        self.assertEqual(rc, 0)
        (self.root / "a.py").unlink()
        out = io.StringIO()
        with redirect_stdout(out):
            rc = self_audit_pack.main(
                ["--root", str(self.root),
                 "--verify", str(manifest)])
        self.assertEqual(rc, 1)
        self.assertIn("missing on disk", out.getvalue())

    def test_verify_bad_json(self):
        bad = self.root / "bad.json"
        bad.write_text("{nope")
        ok, problems = self_audit_pack.verify_manifest(
            self.root, bad)
        self.assertFalse(ok)
        self.assertIn("cannot read manifest", problems[0])


class FallbackParserTest(unittest.TestCase):
    def test_fallback_parse_shapes(self):
        text = ("version: 1\n"
                "adapter: 'unittest'\n"
                "env_allowlist: [PATH, LANG]\n"
                "empty_list: []\n"
                "test:\n"
                "  command: python3 -m pytest -q\n"
                "mutations:\n"
                "  - file: calc.py\n"
                "    find: return a + b\n"
                "    replace: return a - b\n"
                "  - plain\n"
                "nothing:\n")
        cfg = apa._fallback_parse_yaml(text)
        self.assertEqual(cfg["version"], 1)
        self.assertEqual(cfg["adapter"], "unittest")
        self.assertEqual(cfg["env_allowlist"], ["PATH", "LANG"])
        self.assertEqual(cfg["empty_list"], [])
        self.assertEqual(cfg["mutations"][0]["file"], "calc.py")
        self.assertEqual(cfg["mutations"][1], "plain")
        self.assertIsNone(cfg["nothing"])
        self.assertEqual(apa._fallback_parse_yaml(""), {})

    def test_load_config_fallback_and_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "audit.yaml"
            path.write_text(
                "adapter: unittest\n"
                "test:\n  command: python3 -m pytest -q\n"
                "mutations:\n  - file: calc.py\n"
                "    find: a\n    replace: b\n")
            with mock.patch.object(apa, "_aa", None):
                cfg = apa.load_config(path)
                self.assertEqual(cfg["_commands"]["test"],
                                 ["python3", "-m", "pytest", "-q"])
                self.assertEqual(len(cfg["_mutations"]), 1)
                with self.assertRaises(apa.AdapterError):
                    apa.load_config(Path(tmp) / "nope.yaml")
                path.write_text("adapter: bogus\n")
                with self.assertRaises(apa.AdapterError):
                    apa.load_config(path)
                path.write_text("mutations: [1]\n")
                with self.assertRaises(apa.AdapterError):
                    apa.load_config(path)


class RunnerTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "test_sample.py").write_text(
            "import unittest\n"
            "def test_ok():\n    assert True\n"
            "def test_bad():\n    assert False, 'boom'\n"
            "def test_skip():\n    raise unittest.SkipTest('no')\n"
            "def test_fixture(tmp_path):\n    pass\n"
            "class TestPlain:\n"
            "    def test_plain(self):\n        assert True\n"
            "class CaseTest(unittest.TestCase):\n"
            "    def test_case_ok(self):\n        self.assertTrue(True)\n"
            "    def test_case_bad(self):\n        self.fail('x')\n"
            "    @unittest.skip('later')\n"
            "    def test_case_skip(self):\n        pass\n")
        (self.root / "other_test.py").write_text(
            "def test_other():\n    assert True\n")

    def tearDown(self):
        self._tmp.cleanup()

    def test_discover_and_list(self):
        files = apa.discover_test_files(self.root)
        self.assertEqual(len(files), 2)
        names = apa.list_tests(self.root)
        self.assertTrue(any("test_ok" in n for n in names))
        self.assertTrue(any("CaseTest::test_case_ok" in n
                            for n in names))

    def test_run_builtin_counts(self):
        result = apa.run_builtin(self.root)
        counts = result["counts"]
        self.assertEqual(counts["passed"], 4, result)
        self.assertEqual(counts["failed"], 2, result)
        self.assertEqual(counts["skipped"], 3, result)
        self.assertEqual(result["confidence"], "low")

    def test_parse_junit(self):
        xml = ('<testsuites><testsuite tests="5" failures="1" '
               'errors="1" skipped="1"/></testsuites>')
        self.assertEqual(apa._parse_junit(xml),
                         {"total": 5, "passed": 2,
                          "failed": 2, "skipped": 1})
        one = '<testsuite tests="2" failures="0" errors="0" skipped="0"/>'
        self.assertEqual(apa._parse_junit(one)["passed"], 2)
        self.assertIsNone(apa._parse_junit("not xml"))
        self.assertIsNone(apa._parse_junit("<root/>"))

    def test_baseline_builtin_and_pytest_note(self):
        adapter = apa.PytestAdapter(_config(self.root))
        result = adapter.baseline()
        self.assertEqual(result["runner"], "builtin")
        self.assertEqual(result["status"], "failed")
        cfg = _config(self.root, adapter="pytest")
        with mock.patch.object(apa.importlib.util, "find_spec",
                               return_value=None):
            result = apa.PytestAdapter(cfg).baseline()
        self.assertIn("builtin runner used", result["note"])

    def test_baseline_pytest_junit(self):
        cfg = _config(self.root, adapter="pytest",
                      _commands={"test": ["pytest", "-q"]})

        def fake_run(cmd, **kwargs):
            junit = [c for c in cmd
                     if c.startswith("--junitxml=")][0]
            Path(junit.split("=", 1)[1]).write_text(
                '<testsuite tests="3" failures="0" '
                'errors="0" skipped="1"/>')
            return mock.Mock(returncode=0, stdout="ok",
                             stderr="")

        with mock.patch.object(apa.importlib.util, "find_spec",
                               return_value=object()), \
                mock.patch.object(apa.subprocess, "run", fake_run):
            result = apa.PytestAdapter(cfg).baseline()
        self.assertEqual(result["runner"], "pytest")
        self.assertEqual(result["counts"]["passed"], 2)
        self.assertEqual(result["status"], "ok")


class CoverageAndMutateTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "calc.py").write_text(
            "def add(a, b):\n    return a + b\n")
        (self.root / "test_calc.py").write_text(
            "from calc import add\n"
            "def test_add():\n    assert add(1, 2) == 3\n")

    def tearDown(self):
        self._tmp.cleanup()

    def test_coverage_not_checked_paths(self):
        adapter = apa.PytestAdapter(_config(self.root))
        self.assertEqual(adapter.coverage()["status"],
                         "not_checked")
        cfg = _config(self.root,
                      coverage={"artifact": "coverage.json"})
        with mock.patch.object(apa.importlib.util, "find_spec",
                               return_value=None):
            result = apa.PytestAdapter(cfg).coverage()
        self.assertEqual(result["status"], "not_checked")
        self.assertIn("not installed", result["reason"])

    def test_coverage_success_and_failures(self):
        cfg = _config(self.root,
                      coverage={"artifact": "coverage.json"})
        adapter = apa.PytestAdapter(cfg)
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            if "json" in cmd:
                out = Path(cmd[cmd.index("-o") + 1])
                out.write_text(json.dumps({"totals": {
                    "percent_covered": 88.0, "covered_lines": 8,
                    "num_statements": 9, "missing_lines": 1}}))
            return mock.Mock(returncode=0, stdout="", stderr="")

        with mock.patch.object(apa.importlib.util, "find_spec",
                               return_value=object()), \
                mock.patch.object(apa.subprocess, "run", fake_run):
            result = adapter.coverage()
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["percent_covered"], 88.0)
        self.assertTrue((self.root / "coverage.json").is_file())

        def fail_run(cmd, **kwargs):
            return mock.Mock(returncode=1, stdout="",
                             stderr="boom")

        with mock.patch.object(apa.importlib.util, "find_spec",
                               return_value=object()), \
                mock.patch.object(apa.subprocess, "run", fail_run):
            result = adapter.coverage()
        self.assertEqual(result["status"], "failed")

        def no_json_run(cmd, **kwargs):
            return mock.Mock(returncode=0, stdout="", stderr="")

        with mock.patch.object(apa.importlib.util, "find_spec",
                               return_value=object()), \
                mock.patch.object(apa.subprocess, "run",
                                  no_json_run):
            result = adapter.coverage()
        self.assertIn("not produced", result["reason"])

    def test_parse_coverage_json_bad(self):
        self.assertIsNone(apa.parse_coverage_json("nope"))
        self.assertIsNone(apa.parse_coverage_json("{}"))

    def test_mutate_killed_survived_rejected(self):
        adapter = apa.PytestAdapter(_config(self.root))
        killed = adapter.mutate_one(
            {"file": "calc.py", "find": "return a + b",
             "replace": "return a - b"})
        self.assertEqual(killed["verdict"], "killed")
        self.assertTrue(killed["restored"])
        survived = adapter.mutate_one(
            {"file": "calc.py", "find": "def add(a, b):",
             "replace": "def add(a, b):  # same"})
        self.assertEqual(survived["verdict"], "survived")
        with self.assertRaises(apa.MutationRejected):
            adapter.mutate_one(
                {"file": "calc.py", "find": "absent",
                 "replace": "x"})
        with self.assertRaises(apa.MutationRejected):
            adapter.mutate_one(
                {"file": "../outside.py", "find": "a",
                 "replace": "b"})

    def test_pack_and_validate_fallback(self):
        cfg = _config(self.root, _mutations=[
            {"file": "calc.py", "find": "return a + b",
             "replace": "return a - b"},
            {"file": "calc.py", "find": "absent",
             "replace": "x"}])
        adapter = apa.PytestAdapter(cfg)
        out = self.root / "pack"
        with mock.patch.object(apa, "_aa", None):
            evidence = adapter.pack(out)
            ok, problems = apa.validate_pack(out)
            self.assertTrue(ok, problems)
            (out / "evidence.json").write_text("{}")
            ok, problems = apa.validate_pack(out)
            self.assertFalse(ok)
            ok, problems = apa.validate_pack(self.root / "nope")
            self.assertFalse(ok)
        self.assertEqual(evidence["mutations"][0]["verdict"],
                         "killed")
        self.assertEqual(evidence["mutations"][1]["verdict"],
                         "rejected")


class AdapterMainTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "test_ok.py").write_text(
            "def test_ok():\n    assert True\n")
        self.config = self.root / "audit.yaml"
        self.config.write_text("adapter: unittest\ntest:\n  command: [python3, -m, unittest]\n")

    def tearDown(self):
        self._tmp.cleanup()

    def _main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = apa.main(argv)
        return rc, out.getvalue(), err.getvalue()

    def test_main_commands(self):
        rc, out, _ = self._main(
            ["list", "--config", str(self.config)])
        self.assertEqual(rc, 0)
        self.assertIn("test_ok", out)
        rc, _, _ = self._main(
            ["baseline", "--config", str(self.config)])
        self.assertEqual(rc, 0)
        rc, out, _ = self._main(
            ["coverage", "--config", str(self.config)])
        self.assertEqual(rc, 0)
        self.assertIn("not_checked", out)
        rc, _, err = self._main(
            ["mutate", "--config", str(self.config)])
        self.assertEqual(rc, 1)
        self.assertIn("no mutations", err)
        pack = self.root / "pack"
        rc, out, _ = self._main(
            ["pack", "--config", str(self.config),
             "--out", str(pack)])
        self.assertEqual(rc, 0, out)
        rc, out, _ = self._main(["validate", str(pack)])
        self.assertEqual(rc, 0)
        rc, _, _ = self._main(
            ["validate", str(self.root / "nope")])
        self.assertEqual(rc, 1)

    def test_main_mutate_rejected_and_config_error(self):
        (self.root / "calc.py").write_text("x = 1\n")
        rc, _, err = self._main(
            ["mutate", "--config", str(self.config),
             "--file", "calc.py", "--find", "absent",
             "--replace", "y"])
        self.assertEqual(rc, 1)
        self.assertIn("mutation rejected", err)
        bad = self.root / "bad.yaml"
        bad.write_text("adapter: bogus\n")
        with mock.patch.object(apa, "_aa", None):
            rc, _, err = self._main(
                ["list", "--config", str(bad)])
        self.assertEqual(rc, 1)
        self.assertIn("error:", err)


class ScoreRubricCoverageTest(unittest.TestCase):
    """904 gate: score_rubric present in checkout, gated at 80."""

    def setUp(self):
        root = Path(__file__).resolve().parent.parent
        self.rubric_path = root / "templates" / "score-rubric.v1.json"
        self.rubric = json.loads(self.rubric_path.read_text())

    def _payload(self):
        return {
            "rubric_version": self.rubric["rubric_version"],
            "findings": [], "ci_evidence": [{"ref": "ci/run-1"}],
            "categories": [
                {"id": c["id"], "ledger": [],
                 "evidence": f"pack/{c['id']}.log"}
                for c in self.rubric["categories"]]}

    def test_validate_evidence_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "ev.log"
            f.write_text("evidence\n")
            digest = hashlib.sha256(f.read_bytes()).hexdigest()
            out = score_rubric.validate_evidence(
                {"ref": "ev", "path": str(f), "sha256": digest},
                "x")
            self.assertEqual(out["sha256_verified"], digest)
            with self.assertRaises(score_rubric.ScoreError):
                score_rubric.validate_evidence(
                    {"ref": "ev", "path": str(f),
                     "sha256": "0" * 64}, "x")
            with self.assertRaises(score_rubric.ScoreError):
                score_rubric.validate_evidence(
                    {"ref": "ev", "path": str(Path(tmp) / "no")},
                    "x")
            with self.assertRaises(score_rubric.ScoreError):
                score_rubric.validate_evidence("  ", "x")
            with self.assertRaises(score_rubric.ScoreError):
                score_rubric.validate_evidence({}, "x")
            with self.assertRaises(score_rubric.ScoreError):
                score_rubric._num(True, "n")

    def test_validate_rubric_errors(self):
        with self.assertRaises(score_rubric.ScoreError):
            score_rubric.validate_rubric([])
        for mutate in (
                lambda r: r.pop("categories"),
                lambda r: r["categories"].append(
                    dict(r["categories"][0])),
                lambda r: r["categories"][0].update(weight=0),
                lambda r: r["categories"][0].pop("deduction_rules"),
                lambda r: r["categories"][0]["deduction_rules"]
                .append(dict(
                    r["categories"][0]["deduction_rules"][0])),
                lambda r: r["categories"][0]["deduction_rules"][0]
                .update(cap=0),
                lambda r: r["categories"][0].pop("anchors", None),
        ):
            rubric = copy.deepcopy(self.rubric)
            mutate(rubric)
            with self.assertRaises(score_rubric.ScoreError):
                score_rubric.validate_rubric(rubric)

    def test_derive_and_compute_errors(self):
        with self.assertRaises(score_rubric.ScoreError):
            score_rubric.derive_gate_inputs({})
        with self.assertRaises(score_rubric.ScoreError):
            score_rubric.derive_gate_inputs(
                {"findings": [{}], "ci_evidence": []})
        with self.assertRaises(score_rubric.ScoreError):
            score_rubric.derive_gate_inputs(
                {"findings": [], "ci_evidence": "x"})
        with self.assertRaises(score_rubric.ScoreError):
            score_rubric.compute_score(self.rubric, [])
        payload = self._payload()
        payload["categories"].append(
            dict(payload["categories"][0]))
        with self.assertRaises(score_rubric.ScoreError):
            score_rubric.compute_score(self.rubric, payload)
        payload = self._payload()
        payload["categories"][0] = {"ledger": []}
        with self.assertRaises(score_rubric.ScoreError):
            score_rubric.compute_score(self.rubric, payload)

    def test_main_success_and_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            inp = Path(tmp) / "in.json"
            inp.write_text(json.dumps(self._payload()))
            out_file = Path(tmp) / "score.json"
            out = io.StringIO()
            with redirect_stdout(out):
                rc = score_rubric.main(
                    ["--rubric", str(self.rubric_path),
                     "--input", str(inp),
                     "--out", str(out_file)])
            self.assertEqual(rc, 0)
            self.assertEqual(
                json.loads(out_file.read_text())
                ["overall_score_100"], 100.0)
            err = io.StringIO()
            with redirect_stderr(err):
                rc = score_rubric.main(
                    ["--rubric", str(self.rubric_path),
                     "--input", str(Path(tmp) / "nope.json")])
            self.assertEqual(rc, 2)
            self.assertIn("ERROR", err.getvalue())


if __name__ == "__main__":
    unittest.main()

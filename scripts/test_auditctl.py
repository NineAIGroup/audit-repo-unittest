#!/usr/bin/env python3
"""NIN-879 A4a: auditctl preflight fail-closed tests.

Positive control first (clean repo, distinct reviewer, matching
runtime, no secret env, stable evidence -> PASS + fingerprint),
then each of the five fail-closed items broken one at a time,
including the three historical-failure replays named in the
issue: seq1 no reviewer, seq2 sealing an appending file, seq2
fake MCP_API_KEY in env. Secret values must never be printed.

Run: python3 -m unittest discover -s scripts -p 'test_*.py'
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import auditctl

AUTHOR = "sha256:aaaaaaaaaaaa"
REVIEWER = "sha256:bbbbbbbbbbbb"
CURRENT = f"{sys.version_info[0]}.{sys.version_info[1]}"


def make_repo(root):
    repo = root / "clone"
    repo.mkdir()
    env = {**os.environ, "GIT_AUTHOR_NAME": "t",
           "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t"}
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / "f.txt").write_text("x\n")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "init"],
                   check=True, env=env)
    return repo


class PreflightTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.repo = make_repo(self.root)
        self.evidence = self.root / "evidence.log"
        self.evidence.write_text("sealed\n")
        self.config = {
            "author_session": AUTHOR,
            "reviewer_session": REVIEWER,
            "target_python": CURRENT,
            "repo": str(self.repo),
            "evidence": [str(self.evidence)],
            "append_window": 0,
        }
        self.environ = {"PATH": os.environ.get("PATH", "")}

    def tearDown(self):
        self._tmp.cleanup()

    def run_pf(self, **overrides):
        config = {**self.config, **overrides}
        environ = overrides.pop("environ", self.environ) \
            if "environ" in overrides else self.environ
        config.pop("environ", None)
        return auditctl.run_preflight(config, environ=environ,
                                      sleep=lambda s: None)

    def check(self, fingerprint, name):
        return next(c for c in fingerprint["checks"]
                    if c["name"] == name)

    def test_positive_control_passes_with_fingerprint(self):
        ok, fp = self.run_pf()
        self.assertTrue(ok, fp["checks"])
        self.assertEqual(fp["result"], "PASS")
        self.assertTrue(fp["repo_head"])
        self.assertEqual(fp["python"],
                         f"{sys.version_info[0]}.{sys.version_info[1]}."
                         f"{sys.version_info[2]}")

    def test_seq1_no_reviewer_fails(self):
        ok, fp = self.run_pf(reviewer_session=None)
        self.assertFalse(ok)
        self.assertIn("unregistered",
                      self.check(fp, "reviewer")["detail"])

    def test_reviewer_equals_author_fails(self):
        ok, fp = self.run_pf(reviewer_session=AUTHOR)
        self.assertFalse(ok)
        self.assertIn("self-review",
                      self.check(fp, "reviewer")["detail"])

    def test_reviewer_malformed_fails(self):
        ok, fp = self.run_pf(reviewer_session="reviewer-1")
        self.assertFalse(ok)
        self.assertEqual(self.check(fp, "reviewer")["status"], "FAIL")

    def test_runtime_mismatch_fails_without_waiver(self):
        ok, fp = self.run_pf(target_python="2.7")
        self.assertFalse(ok)
        self.assertEqual(self.check(fp, "runtime")["status"], "FAIL")

    def test_runtime_mismatch_with_waiver_recorded(self):
        ok, fp = self.run_pf(target_python="2.7",
                             runtime_waiver="parity proven separately")
        self.assertTrue(ok, fp["checks"])
        self.assertEqual(self.check(fp, "runtime")["status"], "WAIVED")
        self.assertEqual(fp["runtime_waiver"],
                         "parity proven separately")

    def test_seq2_fake_mcp_api_key_fails_names_only(self):
        environ = {**self.environ, "MCP_API_KEY": "fake-value-123"}
        ok, fp = self.run_pf(environ=environ)
        self.assertFalse(ok)
        detail = self.check(fp, "secret-env")["detail"]
        self.assertIn("MCP_API_KEY", detail)
        self.assertNotIn("fake-value-123", json.dumps(fp))

    def test_allowlisted_secret_env_passes(self):
        environ = {**self.environ, "MCP_API_KEY": "fake"}
        ok, fp = self.run_pf(environ=environ,
                             allow_env=["MCP_API_KEY"])
        self.assertTrue(ok, fp["checks"])

    def test_dirty_working_tree_fails(self):
        (self.repo / "f.txt").write_text("changed\n")
        ok, fp = self.run_pf()
        self.assertFalse(ok)
        self.assertIn("dirty", self.check(fp, "repo")["detail"])

    def test_writable_original_repo_fails(self):
        original = self.root / "original"
        original.mkdir()
        ok, fp = self.run_pf(original_repo=str(original))
        self.assertFalse(ok)
        self.assertIn("writable", self.check(fp, "repo")["detail"])

    def test_readonly_original_repo_passes(self):
        original = self.root / "original"
        original.mkdir()
        original.chmod(0o555)
        try:
            ok, fp = self.run_pf(original_repo=str(original))
        finally:
            original.chmod(0o755)
        self.assertTrue(ok, fp["checks"])

    def test_seq2_appending_evidence_fails_without_snapshot(self):
        def append_during_window(_seconds):
            with self.evidence.open("a") as fh:
                fh.write("more\n")
        ok, fp = auditctl.run_preflight(
            self.config, environ=self.environ,
            sleep=append_during_window)
        self.assertFalse(ok)
        self.assertIn("appended", self.check(fp, "evidence")["detail"])

    def test_appending_evidence_snapshot_copied_and_hashed(self):
        snap = self.root / "snap"
        def append_during_window(_seconds):
            with self.evidence.open("a") as fh:
                fh.write("more\n")
        config = {**self.config, "snapshot_dir": str(snap)}
        ok, fp = auditctl.run_preflight(
            config, environ=self.environ, sleep=append_during_window)
        self.assertTrue(ok, fp["checks"])
        [record] = fp["evidence_snapshots"]
        self.assertTrue(record["was_appending"])
        sealed = Path(record["snapshot"]).read_bytes()
        self.assertEqual(hashlib.sha256(sealed).hexdigest(),
                         record["sha256"])

    def test_missing_evidence_fails(self):
        ok, fp = self.run_pf(
            evidence=[str(self.root / "nope.log")])
        self.assertFalse(ok)
        self.assertEqual(self.check(fp, "evidence")["status"], "FAIL")

    def test_cli_preflight_exit_codes_and_json(self):
        script = Path(__file__).resolve().parent / "auditctl.py"
        base = [sys.executable, str(script), "preflight",
                "--author-session", AUTHOR,
                "--target-python", CURRENT,
                "--repo", str(self.repo), "--append-window", "0",
                "--json"]
        env = {"PATH": os.environ.get("PATH", "")}
        good = subprocess.run(
            base + ["--reviewer-session", REVIEWER],
            capture_output=True, text=True, env=env)
        self.assertEqual(good.returncode, 0, good.stdout)
        self.assertEqual(json.loads(good.stdout)["result"], "PASS")
        bad = subprocess.run(base, capture_output=True, text=True,
                             env=env)
        self.assertEqual(bad.returncode, 1)
        self.assertEqual(json.loads(bad.stdout)["result"], "FAIL")

    def test_author_malformed_and_bad_target_fail(self):
        ok, fp = self.run_pf(author_session="me")
        self.assertFalse(ok)
        ok, fp = self.run_pf(target_python="latest")
        self.assertFalse(ok)
        self.assertIn("not X.Y", self.check(fp, "runtime")["detail"])

    def test_non_git_and_missing_original_fail(self):
        plain = self.root / "plain"
        plain.mkdir()
        ok, fp = self.run_pf(repo=str(plain))
        self.assertFalse(ok)
        self.assertIn("not a git", self.check(fp, "repo")["detail"])
        ok, fp = self.run_pf(
            original_repo=str(self.root / "missing"))
        self.assertFalse(ok)
        self.assertIn("does not exist",
                      self.check(fp, "repo")["detail"])
        ok, fp = self.run_pf(repo=str(self.root / "missing"))
        self.assertFalse(ok)

    def test_evidence_symlink_refused(self):
        link = self.root / "link.log"
        link.symlink_to(self.evidence)
        ok, fp = self.run_pf(evidence=[str(link)])
        self.assertFalse(ok)
        self.assertIn("symlink", self.check(fp, "evidence")["detail"])

    def test_stable_evidence_snapshot(self):
        snap = self.root / "snap2"
        ok, fp = self.run_pf(snapshot_dir=str(snap))
        self.assertTrue(ok, fp["checks"])
        [record] = fp["evidence_snapshots"]
        self.assertFalse(record["was_appending"])
        self.assertEqual(Path(record["snapshot"]).read_text(),
                         "sealed\n")

    def test_main_preflight_human_output(self):
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = auditctl.main([
                "preflight", "--author-session", AUTHOR,
                "--reviewer-session", REVIEWER,
                "--target-python", CURRENT,
                "--repo", str(self.repo), "--append-window", "0"])
        # Real environ may carry secret-like names; either verdict
        # must print checks + fingerprint, never a secret value.
        self.assertIn(rc, (0, 1))
        self.assertIn("environment fingerprint:", out.getvalue())
        self.assertIn("preflight:", out.getvalue())

    def test_json_envelope_unifies_exit_and_result(self):
        # NIN-904 contract: one envelope, exit 0/1/2/3.
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = auditctl.main([
                "--json", "preflight",
                "--author-session", AUTHOR,
                "--reviewer-session", REVIEWER,
                "--target-python", CURRENT,
                "--repo", str(self.repo), "--append-window", "0"])
        envelope = json.loads(out.getvalue())
        self.assertEqual(envelope["command"], "preflight")
        self.assertEqual(envelope["exit_code"], rc)
        self.assertIn(rc, (0, 1))
        self.assertEqual(envelope["ok"], rc == 0)
        # Preflight fingerprint arrives as structured result.
        self.assertIn(envelope["result"]["result"],
                      ("PASS", "FAIL"))

    def test_json_envelope_usage_error_is_exit_2(self):
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = auditctl.main(["--json", "gate"])
        self.assertEqual(rc, 2)
        envelope = json.loads(out.getvalue())
        self.assertEqual(envelope["exit_code"], 2)
        self.assertFalse(envelope["ok"])

    def test_preflight_receipt_written(self):
        receipt = self.root / "preflight.json"
        rc = auditctl.main([
            "preflight", "--author-session", AUTHOR,
            "--reviewer-session", REVIEWER,
            "--target-python", CURRENT,
            "--repo", str(self.repo), "--append-window", "0",
            "--json", "--receipt", str(receipt)])
        self.assertIn(rc, (0, 1))
        fingerprint = json.loads(receipt.read_text())
        self.assertIn(fingerprint["result"], ("PASS", "FAIL"))
        self.assertTrue(fingerprint["checks"])

    def test_direct_invocation_warns_bypassing_preflight(self):
        script = (Path(__file__).resolve().parent
                  / "checkpoint_gate.py")
        env = {"PATH": os.environ.get("PATH", "")}
        out = subprocess.run(
            [sys.executable, str(script), "--help"],
            capture_output=True, text=True, env=env)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("bypasses auditctl preflight", out.stderr)
        # Through auditctl: no warning.
        ctl = Path(__file__).resolve().parent / "auditctl.py"
        out = subprocess.run(
            [sys.executable, str(ctl), "gate", "--help"],
            capture_output=True, text=True, env=env)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertNotIn("bypasses auditctl preflight", out.stderr)

    def test_gate_and_pack_passthrough_help(self):
        script = Path(__file__).resolve().parent / "auditctl.py"
        for sub in ("gate", "pack"):
            out = subprocess.run(
                [sys.executable, str(script), sub, "--help"],
                capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertIn("usage", out.stdout.lower())


if __name__ == "__main__":
    unittest.main()

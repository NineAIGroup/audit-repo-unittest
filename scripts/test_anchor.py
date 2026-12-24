#!/usr/bin/env python3
"""Tests for anchor.py (NIN-878 A8-L1). Negative cases are the
point: tampering after anchoring must be detected from pack +
receipt alone, and a failed anchor must be a recorded deviation
at L0, never a silent success."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import anchor


def make_pack(root):
    pack = Path(root) / "pack"
    (pack / "json").mkdir(parents=True)
    (pack / "README.md").write_text("# report\nverdict: Weak\n")
    (pack / "json" / "raw.json").write_text('{"tests": 10}\n')
    return pack


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args],
                          capture_output=True, text=True,
                          check=True)


class AnchorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.pack = make_pack(self.tmp.name)

    def anchored_pack(self):
        ok, receipt = anchor.run_anchor(
            self.pack, "test pack",
            commands=["cat >/dev/null; echo https://example.invalid/c/1"])
        self.assertTrue(ok)
        self.assertEqual(receipt["proof_level"], "L1")
        return receipt

    def test_verify_passes_with_only_pack_and_receipt(self):
        self.anchored_pack()
        ok, level, errors = anchor.verify_pack(self.pack)
        self.assertTrue(ok, errors)
        self.assertEqual(level, "L1")

    def test_receipt_excluded_from_own_hash(self):
        entries_before = anchor.pack_manifest(self.pack)
        self.anchored_pack()
        entries_after = anchor.pack_manifest(self.pack)
        self.assertEqual(entries_before, entries_after)

    def test_tampered_file_detected(self):
        self.anchored_pack()
        (self.pack / "README.md").write_text("# report\nverdict: Strong\n")
        ok, _level, errors = anchor.verify_pack(self.pack)
        self.assertFalse(ok)
        self.assertTrue(any("tampered" in e and "README.md" in e
                            for e in errors), errors)
        self.assertTrue(any("bundle hash mismatch" in e
                            for e in errors), errors)

    def test_missing_and_extra_files_detected(self):
        self.anchored_pack()
        (self.pack / "json" / "raw.json").unlink()
        (self.pack / "sneaky.txt").write_text("added later\n")
        ok, _level, errors = anchor.verify_pack(self.pack)
        self.assertFalse(ok)
        self.assertTrue(any("missing" in e for e in errors), errors)
        self.assertTrue(any("extra" in e for e in errors), errors)

    def test_no_receipt_is_l0_not_pass(self):
        ok, level, errors = anchor.verify_pack(self.pack)
        self.assertFalse(ok)
        self.assertEqual(level, "L0")
        self.assertTrue(any("L0" in e for e in errors), errors)

    def test_failed_anchor_records_deviation_and_stays_l0(self):
        ok, receipt = anchor.run_anchor(
            self.pack, "test pack",
            commands=["echo boom >&2; exit 3"])
        self.assertFalse(ok)
        self.assertEqual(receipt["proof_level"], "L0")
        self.assertEqual(receipt["anchors"], [])
        self.assertTrue(any("exit 3" in d
                            for d in receipt["deviations"]),
                        receipt["deviations"])
        # Receipt is in the pack, so the failure travels with it.
        on_disk = json.loads(
            (self.pack / anchor.RECEIPT_REL).read_text())
        self.assertEqual(on_disk["proof_level"], "L0")
        # And verify agrees it is only internally consistent.
        vok, level, _errors = anchor.verify_pack(self.pack)
        self.assertTrue(vok)
        self.assertEqual(level, "L0")

    def test_no_backend_is_deviation_not_success(self):
        ok, receipt = anchor.run_anchor(self.pack, "test pack")
        self.assertFalse(ok)
        self.assertEqual(receipt["proof_level"], "L0")
        self.assertTrue(receipt["deviations"])

    def test_forged_l1_without_external_anchor_fails(self):
        receipt = self.anchored_pack()
        receipt["anchors"] = []
        ok, _level, errors = anchor.verify_pack(self.pack, receipt)
        self.assertFalse(ok)
        self.assertTrue(any("no external anchor" in e
                            for e in errors), errors)

    def test_l2_claim_rejected(self):
        receipt = self.anchored_pack()
        receipt["proof_level"] = "L2"
        ok, _level, errors = anchor.verify_pack(self.pack, receipt)
        self.assertFalse(ok)
        self.assertTrue(any("L2" in e for e in errors), errors)

    def test_symlink_in_pack_refused(self):
        (self.pack / "link.txt").symlink_to(self.pack / "README.md")
        with self.assertRaises(ValueError):
            anchor.pack_manifest(self.pack)

    def test_cli_anchor_failure_exit_nonzero(self):
        proc = subprocess.run(
            [sys.executable,
             str(Path(__file__).parent / "anchor.py"),
             "anchor", "--pack", str(self.pack),
             "--command", "exit 1"],
            capture_output=True, text=True)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("DEVIATION", proc.stdout)
        self.assertIn("L0", proc.stdout)


class GitAnchorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.pack = make_pack(self.tmp.name)
        base = Path(self.tmp.name)
        self.bare = base / "remote.git"
        subprocess.run(["git", "init", "--bare", "-q",
                        str(self.bare)], check=True)
        self.repo = base / "anchor-repo"
        subprocess.run(["git", "init", "-q", str(self.repo)],
                       check=True)
        git(self.repo, "config", "user.email", "t@example.invalid")
        git(self.repo, "config", "user.name", "anchor test")
        (self.repo / "README.md").write_text("anchor repo\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "init")
        git(self.repo, "remote", "add", "origin", str(self.bare))

    def test_git_tag_anchor_pushed_and_idempotent(self):
        ok, receipt = anchor.run_anchor(
            self.pack, "test pack", git_repo=self.repo)
        self.assertTrue(ok, receipt["deviations"])
        record = receipt["anchors"][0]
        self.assertTrue(record["pushed"])
        # Third party view: the tag exists on the remote.
        ls = subprocess.run(
            ["git", "ls-remote", str(self.bare),
             f"refs/tags/{record['tag']}"],
            capture_output=True, text=True, check=True)
        self.assertIn(record["tag_object"], ls.stdout)
        # Re-anchoring the same bundle is idempotent.
        ok2, receipt2 = anchor.run_anchor(
            self.pack, "test pack", git_repo=self.repo)
        self.assertTrue(ok2, receipt2["deviations"])
        self.assertEqual(receipt2["bundle_sha256"],
                         receipt["bundle_sha256"])

    def test_unpushed_tag_is_not_external(self):
        ok, receipt = anchor.run_anchor(
            self.pack, "test pack", git_repo=self.repo,
            git_push=False)
        self.assertFalse(ok)
        self.assertEqual(receipt["proof_level"], "L0")
        self.assertTrue(any("only locally" in d
                            for d in receipt["deviations"]),
                        receipt["deviations"])

    def test_push_failure_is_deviation(self):
        git(self.repo, "remote", "set-url", "origin",
            str(Path(self.tmp.name) / "does-not-exist.git"))
        ok, receipt = anchor.run_anchor(
            self.pack, "test pack", git_repo=self.repo)
        self.assertFalse(ok)
        self.assertEqual(receipt["proof_level"], "L0")
        self.assertTrue(any("push" in d
                            for d in receipt["deviations"]),
                        receipt["deviations"])


if __name__ == "__main__":
    unittest.main()

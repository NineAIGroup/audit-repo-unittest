#!/usr/bin/env python3
"""NIN-904: self-audit manifest verify (release gate)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import self_audit_pack


class SelfAuditVerifyTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "scripts").mkdir()
        (self.root / "scripts" / "auditctl.py").write_text("# ctl\n")
        self.manifest = self.root / "self-audit-manifest.json"
        self_audit_pack.write_manifest(self.root, self.manifest)

    def tearDown(self):
        self._tmp.cleanup()

    def test_verify_passes_on_same_tree(self):
        ok, problems = self_audit_pack.verify_manifest(
            self.root, self.manifest)
        self.assertTrue(ok, problems)

    def test_verify_fails_on_changed_file(self):
        (self.root / "scripts" / "auditctl.py").write_text("# x\n")
        ok, problems = self_audit_pack.verify_manifest(
            self.root, self.manifest)
        self.assertFalse(ok)
        self.assertTrue(any("auditctl.py" in p for p in problems))

    def test_verify_fails_on_extra_file(self):
        (self.root / "scripts" / "new.py").write_text("# new\n")
        ok, problems = self_audit_pack.verify_manifest(
            self.root, self.manifest)
        self.assertFalse(ok)
        self.assertTrue(any("not in manifest" in p
                            for p in problems))

    def test_verify_fails_on_missing_manifest(self):
        ok, problems = self_audit_pack.verify_manifest(
            self.root, self.root / "nope.json")
        self.assertFalse(ok)
        self.assertTrue(problems)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Tests for checkpoint_gate.py.

Run: python3 -m unittest scripts/test_checkpoint_gate.py
"""
import contextlib
import copy
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import checkpoint_gate as cg

AUTHOR = "sha256:aaaaaaaaaaaa"
REVIEWER = "sha256:bbbbbbbbbbbb"


def passing_bundle(root):
    """A bundle whose four gates all compute to formal PASS."""
    data = cg.new_bundle(AUTHOR, "test-audit")
    times = {
        "plan": ("2026-01-01T00:00:00Z", "2026-01-01T01:00:00Z"),
        "setup": ("2026-01-01T02:00:00Z", "2026-01-01T03:00:00Z"),
        "core": ("2026-01-01T04:00:00Z", "2026-01-01T05:00:00Z"),
        "deliverable": ("2026-01-01T06:00:00Z",
                        "2026-01-01T07:00:00Z"),
    }
    reviewed = {"CP-A": "2026-01-01T01:30:00Z",
                "CP-B": "2026-01-01T03:30:00Z",
                "CP-C": "2026-01-01T05:30:00Z",
                "CP-D": "2026-01-01T07:30:00Z"}
    for phase, (started, ended) in times.items():
        data["phases"][phase] = {"started_at": started,
                                 "ended_at": ended}
    data["handback_at"] = "2026-01-01T08:00:00Z"
    for entry in data["checkpoints"]:
        gate = entry["gate"]
        ev = Path(root) / f"{gate.lower()}-evidence.txt"
        ev.write_text(f"evidence for {gate}\n")
        entry.update({
            "content_verdict": "PASS",
            "formal_verdict": "PASS",
            "reviewer_session": REVIEWER,
            "reviewed_at": reviewed[gate],
            "evidence": [{"path": ev.name,
                          "sha256": hashlib.sha256(
                              ev.read_bytes()).hexdigest()}],
            "checklist": [{"id": cid, "status": "pass"}
                          for cid in cg.REQUIRED_CHECKS[gate]],
            "deviation": None,
        })
    cg.seal_ledger(data, "import", "test-fixture")
    return data


class ValidateBundleTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.data = passing_bundle(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def errors(self, data=None, **kw):
        return cg.validate_bundle(data or self.data, self.root, **kw)

    def test_all_gates_pass_and_require_complete(self):
        errors, computed = self.errors(require_complete=True)
        self.assertEqual(errors, [])
        self.assertEqual(computed, {g: "PASS" for g in cg.GATES})

    def test_missing_evidence_file_fails(self):
        (self.root / "cp-b-evidence.txt").unlink()
        errors, computed = self.errors()
        self.assertEqual(computed["CP-B"], "FAIL")
        self.assertTrue(any("evidence file missing" in e
                            for e in errors), errors)

    def test_empty_evidence_list_fails(self):
        self.data["checkpoints"][0]["evidence"] = []
        errors, computed = self.errors()
        self.assertEqual(computed["CP-A"], "FAIL")
        self.assertTrue(any("evidence list is empty" in e
                            for e in errors), errors)

    def test_tampered_evidence_hash_fails(self):
        (self.root / "cp-c-evidence.txt").write_text("tampered\n")
        errors, computed = self.errors()
        self.assertEqual(computed["CP-C"], "FAIL")
        self.assertTrue(any("hash mismatch" in e for e in errors),
                        errors)

    def test_self_review_fails(self):
        self.data["checkpoints"][0]["reviewer_session"] = AUTHOR
        errors, computed = self.errors()
        self.assertEqual(computed["CP-A"], "FAIL")
        self.assertTrue(any("self-review" in e for e in errors),
                        errors)

    def test_retrospective_review_fails_formal_keeps_content(self):
        # CP-C reviewed after deliverable phase already started:
        # content PASS stays, formal computes FAIL, claiming PASS
        # is an error. This is the NIN-858 shape.
        self.data["checkpoints"][2]["reviewed_at"] = \
            "2026-01-01T06:30:00Z"
        errors, computed = self.errors()
        self.assertEqual(computed["CP-C"], "FAIL")
        self.assertEqual(
            self.data["checkpoints"][2]["content_verdict"], "PASS")
        self.assertTrue(any("retrospective" in e for e in errors),
                        errors)
        # Claiming the honest formal FAIL validates clean.
        self.data["checkpoints"][2]["formal_verdict"] = "FAIL"
        cg.seal_ledger(self.data, "import", "honest-fail")
        errors, computed = self.errors()
        self.assertEqual(errors, [])
        self.assertEqual(computed["CP-C"], "FAIL")

    def test_deviation_claimed_as_pass_fails(self):
        self.data["checkpoints"][3]["deviation"] = \
            "reviewed after handback fixes"
        errors, computed = self.errors()
        self.assertEqual(computed["CP-D"], "FAIL")
        self.assertTrue(any("deviation" in e for e in errors),
                        errors)

    def test_missing_required_checklist_item_fails(self):
        entry = self.data["checkpoints"][1]
        entry["checklist"] = [c for c in entry["checklist"]
                              if c["id"] != "manifests"]
        errors, computed = self.errors()
        self.assertEqual(computed["CP-B"], "FAIL")
        self.assertTrue(any("manifests" in e for e in errors),
                        errors)

    def test_failing_checklist_item_fails(self):
        self.data["checkpoints"][0]["checklist"][0]["status"] = \
            "fail"
        errors, computed = self.errors()
        self.assertEqual(computed["CP-A"], "FAIL")

    def test_skipped_gate_pending_but_next_phase_started(self):
        entry = self.data["checkpoints"][0]
        entry.update({"content_verdict": "PENDING",
                      "formal_verdict": "PENDING",
                      "reviewer_session": None, "reviewed_at": None,
                      "evidence": [], "checklist": []})
        errors, computed = self.errors()
        self.assertEqual(computed["CP-A"], "FAIL")
        self.assertTrue(any("gate skipped" in e for e in errors),
                        errors)

    def test_out_of_order_checkpoints_fail(self):
        self.data["checkpoints"] = list(
            reversed(self.data["checkpoints"]))
        errors, _ = self.errors()
        self.assertTrue(any("in order" in e for e in errors),
                        errors)

    def test_review_before_phase_end_fails(self):
        self.data["checkpoints"][0]["reviewed_at"] = \
            "2026-01-01T00:30:00Z"
        errors, computed = self.errors()
        self.assertEqual(computed["CP-A"], "FAIL")
        self.assertTrue(any("before the gated phase ended" in e
                            for e in errors), errors)

    def test_absolute_evidence_path_fails(self):
        self.data["checkpoints"][0]["evidence"][0]["path"] = \
            "/etc/hosts"
        errors, computed = self.errors()
        self.assertEqual(computed["CP-A"], "FAIL")

    def test_content_fail_formal_fail_validates(self):
        entry = self.data["checkpoints"][0]
        entry["content_verdict"] = "FAIL"
        entry["formal_verdict"] = "FAIL"
        entry["checklist"][0]["status"] = "fail"
        cg.seal_ledger(self.data, "import", "content-fail")
        errors, computed = self.errors()
        self.assertEqual(errors, [])
        self.assertEqual(computed["CP-A"], "FAIL")

    # --- NIN-867 must-fix 1: session regex anchoring ---
    def test_reviewer_session_trailing_newline_is_not_independent(
            self):
        # author + "\n" must not read as a different, valid
        # reviewer session (the $ trailing-newline bypass).
        self.data["checkpoints"][0]["reviewer_session"] = \
            AUTHOR + "\n"
        errors, computed = self.errors()
        self.assertEqual(computed["CP-A"], "FAIL")
        self.assertTrue(any("reviewer_session" in e
                            for e in errors), errors)

    def test_author_session_trailing_newline_fails_validate(self):
        self.data["author_session"] = AUTHOR + "\n"
        errors, _ = self.errors()
        self.assertTrue(any("author_session" in e for e in errors),
                        errors)

    def test_evidence_sha256_trailing_newline_is_malformed(self):
        self.data["checkpoints"][0]["evidence"][0]["sha256"] += "\n"
        errors, computed = self.errors()
        self.assertEqual(computed["CP-A"], "FAIL")
        self.assertTrue(any("sha256 missing or malformed" in e
                            for e in errors), errors)

    # --- NIN-867 must-fix 2: duplicate / unknown checklist ids ---
    def test_duplicate_checklist_id_fail_then_pass_is_formal_fail(
            self):
        self.data["checkpoints"][0]["checklist"] = [
            {"id": "requirement_coverage", "status": "pass"},
            {"id": "safety", "status": "fail"},
            {"id": "safety", "status": "pass"},
            {"id": "gate_placement", "status": "pass"},
            {"id": "fallbacks", "status": "pass"},
        ]
        errors, computed = self.errors()
        self.assertEqual(computed["CP-A"], "FAIL")
        self.assertTrue(any("duplicate checklist item id: safety"
                            in e for e in errors), errors)
        # Honest formal FAIL claim validates (duplicate is a
        # formal-FAIL reason, not a schema error).
        self.data["checkpoints"][0]["formal_verdict"] = "FAIL"
        cg.seal_ledger(self.data, "import", "honest-fail")
        errors, computed = self.errors()
        self.assertEqual(errors, [])
        self.assertEqual(computed["CP-A"], "FAIL")

    def test_unknown_checklist_id_is_rejected(self):
        self.data["checkpoints"][0]["checklist"].append(
            {"id": "unknown_extra", "status": "fail"})
        errors, computed = self.errors()
        self.assertEqual(computed["CP-A"], "FAIL")
        self.assertTrue(any("unknown checklist item id" in e
                            for e in errors), errors)
        # Unknown ids are an error even with an honest FAIL claim.
        self.data["checkpoints"][0]["formal_verdict"] = "FAIL"
        errors, _ = self.errors()
        self.assertTrue(any("unknown checklist item id" in e
                            for e in errors), errors)

    # --- NIN-867 must-fix 3: CP-D handback_at enforcement ---
    def test_cp_d_reviewed_at_or_after_handback_fails(self):
        for reviewed in ("2026-01-01T08:00:00Z",
                         "2026-01-01T09:00:00Z"):
            data = copy.deepcopy(self.data)
            data["checkpoints"][3]["reviewed_at"] = reviewed
            errors, computed = self.errors(
                data, require_complete=True)
            self.assertEqual(computed["CP-D"], "FAIL", reviewed)
            self.assertTrue(any("handback" in e for e in errors),
                            errors)

    def test_cp_d_reviewed_before_handback_passes(self):
        # Fixture: CP-D reviewed 07:30, handback 08:00.
        errors, computed = self.errors(require_complete=True)
        self.assertEqual(errors, [])
        self.assertEqual(computed["CP-D"], "PASS")

    def test_malformed_handback_at_is_validation_error(self):
        for bad in ("garbage", 123, "2026-01-01T08:00:00"):
            data = copy.deepcopy(self.data)
            data["handback_at"] = bad
            data["checkpoints"][3]["reviewed_at"] = \
                "2026-01-01T09:00:00Z"
            errors, computed = self.errors(
                data, require_complete=True)
            self.assertEqual(computed["CP-D"], "FAIL", bad)
            self.assertTrue(any("handback_at" in e
                                for e in errors), (bad, errors))

    def test_null_handback_at_fails_require_complete(self):
        self.data["handback_at"] = None
        cg.seal_ledger(self.data, "import", "pre-handback")
        # Without --require-complete the gates still compute PASS
        # (not yet handed back is a legitimate in-progress state).
        errors, computed = self.errors()
        self.assertEqual(errors, [])
        self.assertEqual(computed["CP-D"], "PASS")
        errors, _ = self.errors(require_complete=True)
        self.assertTrue(any("handback_at" in e and
                            "require-complete" in e
                            for e in errors), errors)

    def test_evidence_symlink_escaping_root_fails(self):
        with tempfile.TemporaryDirectory() as outside:
            secret = Path(outside) / "outside.txt"
            secret.write_text("evidence for CP-A\n")
            link = self.root / "cp-a-evidence.txt"
            link.unlink()
            link.symlink_to(secret)
            # Hash in the bundle matches the outside file; the
            # escape itself must fail the gate.
            errors, computed = self.errors()
            self.assertEqual(computed["CP-A"], "FAIL")
            self.assertTrue(any("escapes the root" in e
                                for e in errors), errors)

    def test_malformed_bundle_errors_not_crash(self):
        for bad in (None, [], {"checkpoints": "x"},
                    {"schema_version": 1, "phases": [],
                     "checkpoints": [1, None]}):
            errors, _ = cg.validate_bundle(bad, self.root)
            self.assertTrue(errors, bad)


class ToolIdentityTest(unittest.TestCase):
    """NIN-877 A7: tool identity pinned into every bundle."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.data = passing_bundle(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def detailed(self, data=None, **kw):
        return cg.validate_bundle_detailed(
            data or self.data, self.root, **kw)

    def reseal(self, data):
        data["ledger"] = []
        cg.seal_ledger(data, "import", "test-fixture")
        return data

    def test_new_bundle_records_complete_identity(self):
        tool = cg.new_bundle(AUTHOR, "t")["tool"]
        self.assertEqual(tool["name"], cg.TOOL_NAME)
        self.assertEqual(tool["version"], cg.TOOL_VERSION)
        self.assertEqual(tool["schema_version"], cg.SCHEMA_VERSION)
        self.assertRegex(tool["binary_sha256"], r"^[0-9a-f]{64}$")
        self.assertNotEqual(tool["binary_sha256"],
                            cg.PLACEHOLDER_SHA256)
        # NIN-904: whole scripts/ tree, incl. auditctl/adapters.
        self.assertEqual(
            tool["source_files"],
            cg.tool_source_files(cg._toolkit_root()))
        for rel in ("scripts/auditctl.py",
                    "scripts/audit_adapter.py",
                    "scripts/checkpoint_gate.py",
                    "scripts/report_pack.py"):
            self.assertIn(rel, tool["source_files"])
        # No adapter layer yet: nulls with a stated reason.
        self.assertIsNone(tool["adapter"]["name"])
        self.assertIsNone(tool["adapter"]["version"])
        self.assertTrue(tool["adapter"]["reason"])
        # Commit is a real 40-hex or null with a reason.
        if tool["git_commit"] is None:
            self.assertTrue(tool["git_commit_reason"])
        else:
            self.assertRegex(tool["git_commit"], r"^[0-9a-f]{40}$")

    def test_source_hash_changes_with_one_gate_line(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "scripts").mkdir()
            gate = root / "scripts" / "checkpoint_gate.py"
            gate.write_text("def gate():\n    return 'PASS'\n")
            (root / "scripts" / "report_pack.py").write_text(
                "# pack\n")
            before = cg._source_tree_sha256(root)
            self.assertEqual(before, cg._source_tree_sha256(root))
            gate.write_text("def gate():\n    return 'FAIL'\n")
            self.assertNotEqual(before,
                                cg._source_tree_sha256(root))
            # NIN-904: editing a non-gate script (auditctl) also
            # changes the pinned hash; adding a script does too.
            changed = cg._source_tree_sha256(root)
            (root / "scripts" / "auditctl.py").write_text("# ctl\n")
            self.assertNotEqual(changed,
                                cg._source_tree_sha256(root))
            # Identity over a non-git copy: commit unknown+reason.
            identity = cg.tool_identity(root)
            self.assertIsNone(identity["git_commit"])
            self.assertIn("not a git checkout",
                          identity["git_commit_reason"])
            self.assertEqual(identity["binary_sha256"],
                             cg._source_tree_sha256(root))

    def test_validate_cli_prints_both_identities(self):
        bundle = self.root / "bundle.json"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cg.main(
                ["init", str(bundle), "--author-session", AUTHOR]),
                0)
            self.assertEqual(cg.main(["validate", str(bundle)]), 0)
        text = out.getvalue()
        self.assertIn("validator tool: audit-repo-unittest", text)
        self.assertIn("bundle tool: audit-repo-unittest", text)
        self.assertIn("binary_sha256", text)
        self.assertIn("VALID:", text)

    def test_major_tool_version_mismatch_refuses(self):
        self.data["tool"]["version"] = "2.0.0"
        self.reseal(self.data)
        errors, _computed, _warnings = self.detailed()
        self.assertTrue(any("tool major version mismatch" in e
                            and "major-2 validator" in e
                            for e in errors), errors)

    def test_major_schema_version_mismatch_refuses(self):
        self.data["schema_version"] = "checkpoint-gate/2.0"
        self.data["tool"]["schema_version"] = "checkpoint-gate/2.0"
        self.reseal(self.data)
        errors, _computed, _warnings = self.detailed()
        self.assertTrue(any("schema major version mismatch" in e
                            for e in errors), errors)

    def test_minor_version_difference_warns_not_fails(self):
        self.data["tool"]["version"] = "1.1.0"
        self.reseal(self.data)
        errors, computed, warnings = self.detailed(
            require_complete=True)
        self.assertEqual(errors, [])
        self.assertEqual(computed, {g: "PASS" for g in cg.GATES})
        self.assertTrue(any("same major" in w for w in warnings),
                        warnings)

    def test_legacy_bundle_without_identity_validates(self):
        # Sealed before A7: no tool key at seal time, so the
        # ledger digest has no identity component.
        del self.data["tool"]
        self.reseal(self.data)
        errors, computed, warnings = self.detailed(
            require_complete=True)
        self.assertEqual(errors, [])
        self.assertEqual(computed, {g: "PASS" for g in cg.GATES})
        self.assertTrue(any("LEGACY" in w for w in warnings),
                        warnings)
        bundle = self.root / "legacy.json"
        bundle.write_text(json.dumps(self.data, indent=2) + "\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cg.main(["validate", str(bundle)]), 0)
        self.assertIn("LEGACY", out.getvalue())

    def test_tampered_git_commit_breaks_ledger(self):
        self.data["tool"]["git_commit"] = "f" * 40
        errors, _computed, _warnings = self.detailed()
        self.assertTrue(any("ledger" in e for e in errors), errors)

    def test_tampered_binary_sha256_breaks_ledger(self):
        digest = self.data["tool"]["binary_sha256"]
        self.data["tool"]["binary_sha256"] = (
            "0" if digest[0] != "0" else "1") + digest[1:]
        errors, _computed, _warnings = self.detailed()
        self.assertTrue(any("ledger" in e for e in errors), errors)

    def test_stripped_identity_is_not_legacy(self):
        # Deleting the identity after sealing breaks the ledger;
        # it must not downgrade to the legacy warning path.
        del self.data["tool"]
        errors, _computed, warnings = self.detailed()
        self.assertTrue(any("ledger" in e for e in errors), errors)
        self.assertFalse(any("LEGACY" in w for w in warnings),
                         warnings)

    def test_malformed_identity_is_error_not_legacy(self):
        for bad in (None, "x", {"name": "audit-repo-unittest"}):
            data = copy.deepcopy(self.data)
            data["tool"] = bad
            self.reseal(data)
            errors, _c, warnings = self.detailed(data)
            self.assertTrue(errors, bad)
            self.assertFalse(any("LEGACY" in w for w in warnings),
                             (bad, warnings))

    def test_malformed_binary_sha256_rejected(self):
        self.data["tool"]["binary_sha256"] = "not-a-hash"
        self.reseal(self.data)
        errors, _c, _w = self.detailed()
        self.assertTrue(any("binary_sha256" in e for e in errors),
                        errors)

    def test_placeholder_identity_beside_formal_pass_refused(self):
        self.data["tool"] = cg.skeleton_tool_identity()
        self.reseal(self.data)
        errors, _c, warnings = self.detailed()
        self.assertTrue(any("placeholder" in e for e in errors),
                        errors)
        self.assertTrue(any("placeholder" in w for w in warnings),
                        warnings)

    def test_different_source_hash_warns_not_fails(self):
        # A bundle from another tool build (resealed here only to
        # isolate the check): provenance warning, still valid.
        self.data["tool"]["binary_sha256"] = "a" * 64
        self.reseal(self.data)
        errors, _c, warnings = self.detailed(require_complete=True)
        self.assertEqual(errors, [])
        self.assertTrue(any("different tool build" in w
                            for w in warnings), warnings)


class LedgerTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.data = passing_bundle(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def test_edited_stamp_breaks_ledger(self):
        self.data["phases"]["plan"]["ended_at"] = \
            "2026-01-01T00:30:00Z"
        errors, _ = cg.validate_bundle(self.data, self.root)
        self.assertTrue(any("ledger" in e for e in errors), errors)

    def test_edited_ledger_entry_breaks_chain(self):
        self.data["ledger"][0]["detail"] = "forged"
        errors, _ = cg.validate_bundle(self.data, self.root)
        self.assertTrue(any("ledger entry 1" in e for e in errors),
                        errors)

    def test_unsealed_bundle_fails(self):
        self.data["ledger"] = []
        errors, _ = cg.validate_bundle(self.data, self.root)
        self.assertTrue(any("unsealed" in e for e in errors),
                        errors)

    def test_edited_audit_id_breaks_ledger(self):
        # audit_id is inside the state digest: reattributing the
        # bundle to another audit breaks validation.
        self.data["audit_id"] = "another-audit"
        errors, _ = cg.validate_bundle(self.data, self.root)
        self.assertTrue(any("ledger" in e for e in errors), errors)

    def test_edited_schema_version_breaks_ledger(self):
        self.data["schema_version"] = "checkpoint-gate/9.9"
        self.assertTrue(cg._ledger_errors(self.data))


class LedgerMutationPrecheckTest(unittest.TestCase):
    """Mutating commands verify the existing ledger before sealing,
    so a hand-edited FAIL cannot be laundered by a normal command."""

    def _record_args(self, bundle, gate, reviewer, ev):
        args = ["record", str(bundle), "--gate", gate,
                "--content-verdict", "PASS",
                "--reviewer-session", reviewer,
                "--evidence", str(ev)]
        for cid in cg.REQUIRED_CHECKS[gate]:
            args += ["--check", f"{cid}=pass"]
        return args

    def _tampered_fail_bundle(self, root):
        """CP-A formal FAIL sealed, then hand-edited to PASS."""
        bundle = root / "bundle.json"
        ev = root / "plan.md"
        ev.write_text("plan\n")
        cg.main(["init", str(bundle), "--author-session", AUTHOR,
                 "--audit-id", "test-audit"])
        cg.main(["phase", str(bundle), "plan", "--start"])
        cg.main(["phase", str(bundle), "plan", "--end"])
        rc = cg.main(self._record_args(bundle, "CP-A", AUTHOR, ev))
        self.assertEqual(rc, 1)  # self-review formal FAIL
        data = json.loads(bundle.read_text())
        data["checkpoints"][0]["reviewer_session"] = REVIEWER
        data["checkpoints"][0]["formal_verdict"] = "PASS"
        bundle.write_text(json.dumps(data, indent=2) + "\n")
        self.assertEqual(cg.main(["validate", str(bundle)]), 1)
        return bundle, ev

    def test_record_other_gate_does_not_launder_tamper(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle, ev = self._tampered_fail_bundle(root)
            before = bundle.read_bytes()
            rc = cg.main(self._record_args(bundle, "CP-B",
                                           REVIEWER, ev))
            self.assertEqual(rc, 1)
            self.assertEqual(bundle.read_bytes(), before)
            self.assertEqual(cg.main(["validate", str(bundle)]), 1)

    def test_phase_end_does_not_launder_tamper(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle = root / "bundle.json"
            cg.main(["init", str(bundle),
                     "--author-session", AUTHOR])
            cg.main(["phase", str(bundle), "plan", "--start"])
            data = json.loads(bundle.read_text())
            data["author_session"] = REVIEWER
            bundle.write_text(json.dumps(data, indent=2) + "\n")
            before = bundle.read_bytes()
            self.assertEqual(cg.main(
                ["phase", str(bundle), "plan", "--end"]), 1)
            self.assertEqual(bundle.read_bytes(), before)

    def test_phase_start_and_advance_plan_reject_tamper(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle = root / "bundle.json"
            cg.main(["init", str(bundle),
                     "--author-session", AUTHOR,
                     "--audit-id", "test-audit"])
            data = json.loads(bundle.read_text())
            data["audit_id"] = "another-audit"
            bundle.write_text(json.dumps(data, indent=2) + "\n")
            before = bundle.read_bytes()
            self.assertEqual(cg.main(
                ["phase", str(bundle), "plan", "--start"]), 1)
            self.assertEqual(cg.main(
                ["advance", str(bundle), "--to", "plan"]), 1)
            self.assertEqual(bundle.read_bytes(), before)

    def test_handback_does_not_launder_tamper(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            data = passing_bundle(root)
            data["handback_at"] = None
            cg.seal_ledger(data, "import", "pre-handback")
            data["checkpoints"][0]["reviewer_session"] = AUTHOR
            bundle = root / "bundle.json"
            bundle.write_text(json.dumps(data, indent=2) + "\n")
            before = bundle.read_bytes()
            self.assertEqual(cg.main(["handback", str(bundle)]), 1)
            self.assertEqual(bundle.read_bytes(), before)

    def test_malformed_ledger_rejected_cleanly(self):
        variants = [
            "x",
            ["x"],
            [{"seq": 1, "ts": "t", "action": "init", "detail": "",
              "state_digest": "0" * 64, "prev_hash": "0" * 64}],
            [],
            None,
        ]
        for bad in variants:
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                bundle = root / "bundle.json"
                ev = root / "plan.md"
                ev.write_text("plan\n")
                cg.main(["init", str(bundle),
                         "--author-session", AUTHOR])
                data = json.loads(bundle.read_text())
                data["ledger"] = bad
                bundle.write_text(json.dumps(data, indent=2) + "\n")
                before = bundle.read_bytes()
                commands = [
                    ["advance", str(bundle), "--to", "plan"],
                    ["phase", str(bundle), "plan", "--start"],
                    ["handback", str(bundle)],
                    self._record_args(bundle, "CP-A", REVIEWER, ev),
                ]
                for argv in commands:
                    with self.subTest(ledger=bad, argv=argv[:2]):
                        self.assertEqual(cg.main(argv), 1)
                        self.assertEqual(bundle.read_bytes(), before)

    def test_honest_pending_and_fail_still_mutate(self):
        # Ledger-only pre-check: PENDING gates and an honest formal
        # FAIL (fix round) are legal state to mutate from.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle = root / "bundle.json"
            ev = root / "plan.md"
            ev.write_text("plan\n")
            cg.main(["init", str(bundle),
                     "--author-session", AUTHOR])
            self.assertEqual(cg.main(
                ["advance", str(bundle), "--to", "plan"]), 0)
            cg.main(["phase", str(bundle), "plan", "--end"])
            self.assertEqual(cg.main(self._record_args(
                bundle, "CP-A", AUTHOR, ev)), 1)  # honest FAIL
            self.assertEqual(cg.main(self._record_args(
                bundle, "CP-A", REVIEWER, ev)), 0)  # fix round
            self.assertEqual(cg.main(["validate", str(bundle)]), 0)


class CliFlowTest(unittest.TestCase):
    def _bundle_with_plan(self, root):
        bundle = root / "bundle.json"
        self.assertEqual(cg.main(
            ["init", str(bundle), "--author-session", AUTHOR]), 0)
        self.assertEqual(cg.main(
            ["phase", str(bundle), "plan", "--start"]), 0)
        self.assertEqual(cg.main(
            ["phase", str(bundle), "plan", "--end"]), 0)
        ev = root / "plan.md"
        ev.write_text("plan\n")
        return bundle, ev

    def _record_args(self, bundle, ev, reviewer=REVIEWER,
                     checks=None):
        args = ["record", str(bundle), "--gate", "CP-A",
                "--content-verdict", "PASS",
                "--reviewer-session", reviewer,
                "--evidence", str(ev)]
        for cid, status in (checks if checks is not None else
                            [(c, "pass") for c in
                             cg.REQUIRED_CHECKS["CP-A"]]):
            args += ["--check", f"{cid}={status}"]
        return args

    def test_init_author_session_trailing_newline_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td) / "bundle.json"
            self.assertEqual(cg.main(
                ["init", str(bundle), "--author-session",
                 AUTHOR + "\n"]), 1)
            self.assertFalse(bundle.exists())

    def test_record_reviewer_trailing_newline_not_independent(self):
        with tempfile.TemporaryDirectory() as td:
            bundle, ev = self._bundle_with_plan(Path(td))
            self.assertEqual(cg.main(self._record_args(
                bundle, ev, reviewer=AUTHOR + "\n")), 1)
            data = json.loads(bundle.read_text())
            self.assertEqual(
                data["checkpoints"][0]["formal_verdict"], "FAIL")

    def test_record_duplicate_check_id_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            bundle, ev = self._bundle_with_plan(Path(td))
            checks = [("requirement_coverage", "pass"),
                      ("safety", "fail"), ("safety", "pass"),
                      ("gate_placement", "pass"),
                      ("fallbacks", "pass")]
            before = bundle.read_text()
            self.assertEqual(cg.main(self._record_args(
                bundle, ev, checks=checks)), 1)
            self.assertEqual(bundle.read_text(), before)

    def test_record_unknown_check_id_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            bundle, ev = self._bundle_with_plan(Path(td))
            checks = [(c, "pass")
                      for c in cg.REQUIRED_CHECKS["CP-A"]]
            checks.append(("unknown_extra", "fail"))
            before = bundle.read_text()
            self.assertEqual(cg.main(self._record_args(
                bundle, ev, checks=checks)), 1)
            self.assertEqual(bundle.read_text(), before)

    def test_now_has_microsecond_precision(self):
        stamp = cg._now()
        self.assertRegex(
            stamp, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}"
                   r"\.\d{6}Z$")
        self.assertIsNotNone(cg._parse_ts(stamp))

    def test_init_phase_record_validate_round_trip(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle = root / "bundle.json"
            self.assertEqual(cg.main(
                ["init", str(bundle), "--author-session", AUTHOR]), 0)
            self.assertEqual(cg.main(
                ["phase", str(bundle), "plan", "--start"]), 0)
            self.assertEqual(cg.main(
                ["phase", str(bundle), "plan", "--end"]), 0)
            # Stamps are not rewritten.
            self.assertEqual(cg.main(
                ["phase", str(bundle), "plan", "--end"]), 1)
            ev = root / "plan.md"
            ev.write_text("plan\n")
            args = ["record", str(bundle), "--gate", "CP-A",
                    "--content-verdict", "PASS",
                    "--reviewer-session", REVIEWER,
                    "--evidence", str(ev)]
            for cid in cg.REQUIRED_CHECKS["CP-A"]:
                args += ["--check", f"{cid}=pass"]
            self.assertEqual(cg.main(args), 0)
            data = json.loads(bundle.read_text())
            self.assertEqual(data["checkpoints"][0]["formal_verdict"],
                             "PASS")
            # A passed gate is final.
            self.assertEqual(cg.main(args), 1)
            self.assertEqual(cg.main(["validate", str(bundle)]), 0)
            self.assertEqual(cg.main(
                ["validate", str(bundle), "--require-complete"]), 1)

    def test_record_self_review_computes_formal_fail(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle = root / "bundle.json"
            cg.main(["init", str(bundle),
                     "--author-session", AUTHOR])
            cg.main(["phase", str(bundle), "plan", "--start"])
            cg.main(["phase", str(bundle), "plan", "--end"])
            ev = root / "plan.md"
            ev.write_text("plan\n")
            args = ["record", str(bundle), "--gate", "CP-A",
                    "--content-verdict", "PASS",
                    "--reviewer-session", AUTHOR,
                    "--evidence", str(ev)]
            for cid in cg.REQUIRED_CHECKS["CP-A"]:
                args += ["--check", f"{cid}=pass"]
            self.assertEqual(cg.main(args), 1)
            data = json.loads(bundle.read_text())
            self.assertEqual(data["checkpoints"][0]["formal_verdict"],
                             "FAIL")
            self.assertEqual(data["checkpoints"][0]["content_verdict"],
                             "PASS")


class AdvanceTest(unittest.TestCase):
    def _bundle_at_cp_a(self, root, reviewer=REVIEWER):
        bundle = root / "bundle.json"
        cg.main(["init", str(bundle), "--author-session", AUTHOR])
        cg.main(["phase", str(bundle), "plan", "--start"])
        cg.main(["phase", str(bundle), "plan", "--end"])
        ev = root / "plan.md"
        ev.write_text("plan\n")
        args = ["record", str(bundle), "--gate", "CP-A",
                "--content-verdict", "PASS",
                "--reviewer-session", reviewer,
                "--evidence", str(ev)]
        for cid in cg.REQUIRED_CHECKS["CP-A"]:
            args += ["--check", f"{cid}=pass"]
        return bundle, cg.main(args)

    def test_advance_blocked_while_gate_pending(self):
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td) / "bundle.json"
            cg.main(["init", str(bundle),
                     "--author-session", AUTHOR])
            self.assertEqual(cg.main(
                ["advance", str(bundle), "--to", "setup"]), 1)
            self.assertEqual(cg.main(
                ["phase", str(bundle), "setup", "--start"]), 1)
            data = json.loads(bundle.read_text())
            self.assertIsNone(
                data["phases"]["setup"]["started_at"])

    def test_advance_blocked_after_formal_fail_then_allowed(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle, rc = self._bundle_at_cp_a(root, reviewer=AUTHOR)
            self.assertEqual(rc, 1)  # self-review formal FAIL
            self.assertEqual(cg.main(
                ["advance", str(bundle), "--to", "setup"]), 1)
            # Fix round: independent reviewer supersedes the FAIL
            # while setup has not started; ledger keeps both.
            ev = root / "plan.md"
            args = ["record", str(bundle), "--gate", "CP-A",
                    "--content-verdict", "PASS",
                    "--reviewer-session", REVIEWER,
                    "--evidence", str(ev)]
            for cid in cg.REQUIRED_CHECKS["CP-A"]:
                args += ["--check", f"{cid}=pass"]
            self.assertEqual(cg.main(args), 0)
            self.assertEqual(cg.main(
                ["advance", str(bundle), "--to", "setup"]), 0)
            data = json.loads(bundle.read_text())
            actions = [(e["action"], e["detail"])
                       for e in data["ledger"]]
            self.assertIn(("record", "CP-A:FAIL"), actions)
            self.assertIn(("record", "CP-A:PASS"), actions)
            self.assertEqual(cg.main(["validate", str(bundle)]), 0)

    def test_handback_requires_cp_d_and_closes_records(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle, rc = self._bundle_at_cp_a(root)
            self.assertEqual(rc, 0)
            self.assertEqual(cg.main(["handback", str(bundle)]), 1)


if __name__ == "__main__":
    unittest.main()

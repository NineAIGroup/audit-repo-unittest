"""A4b tests: persistence, idempotency, resume, tamper detection."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_state


class AuditStateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "state"

    def tearDown(self):
        self.tmp.cleanup()

    def advance_to(self, phase):
        """Complete every phase before ``phase`` (ordered begin)."""
        for name in audit_state.PHASES:
            if name == phase:
                return
            if name == "init":
                continue
            audit_state.begin(self.dir, name)
            audit_state.complete(self.dir, name)

    def file_hash(self):
        return hashlib.sha256(
            audit_state.state_path(self.dir).read_bytes()).hexdigest()

    def test_init_idempotent_file_unchanged(self):
        state, created = audit_state.init(self.dir)
        self.assertTrue(created)
        before = self.file_hash()
        again, created2 = audit_state.init(self.dir)
        self.assertFalse(created2)
        self.assertEqual(state["run_id"], again["run_id"])
        self.assertEqual(before, self.file_hash())

    def test_complete_idempotent_no_reseal(self):
        audit_state.init(self.dir)
        audit_state.begin(self.dir, "discover")
        evidence = Path(self.tmp.name) / "ev.json"
        evidence.write_text("{}\n", encoding="utf-8")
        _, result = audit_state.complete(
            self.dir, "discover", evidence=str(evidence))
        self.assertEqual(result, "completed")
        before = self.file_hash()
        history_len = len(audit_state.load(self.dir)["history"])
        _, result2 = audit_state.complete(
            self.dir, "discover", evidence=str(evidence))
        self.assertEqual(result2, "already_done")
        self.assertEqual(before, self.file_hash())
        self.assertEqual(
            history_len, len(audit_state.load(self.dir)["history"]))

    def test_kill_then_resume_marks_interrupted_once(self):
        audit_state.init(self.dir)
        # A worker that begins a phase and is killed before
        # completing it: the ledger must survive and resume must
        # not duplicate or lose the attempt.
        code = (
            "import sys, time;"
            f"sys.path.insert(0, {str(Path(__file__).resolve().parent)!r});"
            "import audit_state;"
            + ("audit_state.begin(%r, 'discover');"
               "audit_state.complete(%r, 'discover');"
               "audit_state.begin(%r, 'inventory');"
               "audit_state.complete(%r, 'inventory');"
               "audit_state.begin(%r, 'baseline');"
               % ((str(self.dir),) * 5))
            + "time.sleep(60)"
        )
        proc = subprocess.Popen([sys.executable, "-c", code])
        try:
            # Wait until the begin is persisted, then kill.
            for _ in range(200):
                try:
                    state = audit_state.load(self.dir)
                except Exception:
                    state = None
                if state and state["phases"]["baseline"]["status"] == "running":
                    break
                proc.poll()
                import time
                time.sleep(0.05)
            else:
                self.fail("worker never persisted running state")
        finally:
            proc.kill()
            proc.wait(timeout=10)
        state, interrupted, next_phase = audit_state.resume(self.dir)
        self.assertEqual(interrupted, ["baseline"])
        self.assertEqual(state["phases"]["baseline"]["status"], "failed")
        self.assertEqual(state["phases"]["baseline"]["failure"],
                         "interrupted")
        events = [e["event"] for e in state["history"]
                  if e["phase"] == "baseline"]
        self.assertEqual(events, ["started", "interrupted"])
        # Resume again: idempotent, file untouched.
        before = self.file_hash()
        _, interrupted2, _ = audit_state.resume(self.dir)
        self.assertEqual(interrupted2, [])
        self.assertEqual(before, self.file_hash())
        # The phase can be re-run after interruption.
        audit_state.begin(self.dir, "baseline")
        _, result = audit_state.complete(self.dir, "baseline")
        self.assertEqual(result, "completed")

    def test_failed_attempt_is_saved(self):
        audit_state.init(self.dir)
        self.advance_to("coverage")
        audit_state.begin(self.dir, "coverage")
        audit_state.fail(self.dir, "coverage", "tool missing")
        state = audit_state.load(self.dir)
        self.assertEqual(state["phases"]["coverage"]["status"], "failed")
        failed = [e for e in state["history"]
                  if e["event"] == "failed"]
        self.assertEqual(failed[-1]["detail"]["reason"], "tool missing")

    def test_not_implemented_phase_is_honest_and_recorded(self):
        audit_state.init(self.dir)
        _, result = audit_state.run_phase(self.dir, "anchor")
        self.assertEqual(result, "not_implemented")
        state = audit_state.load(self.dir)
        self.assertEqual(state["phases"]["anchor"]["status"], "failed")
        self.assertEqual(
            state["history"][-1]["event"], "not_implemented")
        rc = audit_state.main(
            ["run", "diff", "--state-dir", str(self.dir)])
        self.assertEqual(rc, 3)

    def test_hand_edited_state_is_detected(self):
        audit_state.init(self.dir)
        path = audit_state.state_path(self.dir)
        state = json.loads(path.read_text(encoding="utf-8"))
        state["phases"]["baseline"]["status"] = "done"  # forge
        path.write_text(json.dumps(state), encoding="utf-8")
        with self.assertRaises(audit_state.TamperError):
            audit_state.load(self.dir)
        rc = audit_state.main(
            ["status", "--state-dir", str(self.dir)])
        self.assertEqual(rc, 2)

    def test_history_edit_breaks_chain(self):
        audit_state.init(self.dir)
        self.advance_to("inventory")
        audit_state.begin(self.dir, "inventory")
        path = audit_state.state_path(self.dir)
        state = json.loads(path.read_text(encoding="utf-8"))
        state["history"][0]["detail"]["run_id"] = "forged"
        # Even fixing the outer state_hash cannot hide it: the
        # per-entry chain hash still mismatches.
        state["state_hash"] = audit_state._state_hash(state)
        path.write_text(json.dumps(state), encoding="utf-8")
        with self.assertRaises(audit_state.TamperError):
            audit_state.load(self.dir)

    def test_complete_without_begin_records_failure(self):
        audit_state.init(self.dir)
        with self.assertRaises(audit_state.StateError):
            audit_state.complete(self.dir, "score")
        state = audit_state.load(self.dir)
        self.assertEqual(state["history"][-1]["event"], "failed")

    def test_out_of_order_begin_refused_and_recorded(self):
        # NIN-904: begin may not skip earlier phases.
        audit_state.init(self.dir)
        with self.assertRaises(audit_state.StateError):
            audit_state.begin(self.dir, "baseline")
        state = audit_state.load(self.dir)
        self.assertEqual(state["phases"]["baseline"]["status"],
                         "pending")
        last = state["history"][-1]
        self.assertEqual(last["event"], "failed")
        self.assertIn("out-of-order", last["detail"]["reason"])
        # In-order begin still works after the refusal.
        self.advance_to("baseline")
        _, result = audit_state.begin(self.dir, "baseline")
        self.assertEqual(result, "started")

    def test_cli_round_trip(self):
        self.assertEqual(audit_state.main(
            ["init", "--state-dir", str(self.dir), "--json"]), 0)
        self.assertEqual(audit_state.main(
            ["init", "--state-dir", str(self.dir), "--json"]), 0)
        self.assertEqual(audit_state.main(
            ["status", "--state-dir", str(self.dir), "--json"]), 0)
        self.assertEqual(audit_state.main(
            ["resume", "--state-dir", str(self.dir), "--json"]), 0)


class AuditctlDispatchTest(unittest.TestCase):
    def test_auditctl_owns_state_and_phase_commands(self):
        import auditctl
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = str(Path(tmp) / "state")
            self.assertEqual(auditctl.main(
                ["init", "--state-dir", state_dir]), 0)
            self.assertEqual(auditctl.main(
                ["status", "--state-dir", state_dir]), 0)
            # Unimplemented phase: honest exit 3, attempt recorded.
            self.assertEqual(auditctl.main(
                ["anchor", "--state-dir", state_dir]), 3)
            state = audit_state.load(state_dir)
            self.assertEqual(state["history"][-1]["event"],
                             "not_implemented")


if __name__ == "__main__":
    unittest.main()

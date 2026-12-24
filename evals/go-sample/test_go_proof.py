"""NIN-886 tests: live Go proof (requires go; CI sets it up)."""
import json
import tempfile
import unittest
from pathlib import Path

import run_proof

HERE = Path(__file__).resolve().parent


class TestGoProof(unittest.TestCase):
    def test_config_declares_go_command(self):
        cfg = json.loads((HERE / "audit.config.json").read_text())
        self.assertEqual(cfg["command"][:2], ["go", "test"])
        self.assertEqual(len(cfg["mutations"]), 5)

    def test_live_proof(self):
        if not run_proof.go_bin():
            self.skipTest("go binary not available")
        with tempfile.TemporaryDirectory() as tmp:
            res = run_proof.run(tmp)
            self.assertEqual(res["baseline_exit"], 0)
            self.assertEqual(res["tests_passed"], 5)
            self.assertEqual(res["coverage_pct"], 100.0)
            self.assertEqual(res["killed"], 4)
            self.assertEqual(res["survived_ids"], ["M02"])
            self.assertEqual(res["pack_validate_exit"], 0)
            self.assertTrue(res["recompute"]["matches_pack"])


if __name__ == "__main__":
    unittest.main()

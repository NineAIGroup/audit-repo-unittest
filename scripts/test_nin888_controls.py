#!/usr/bin/env python3
"""NIN-888 A1a: re-run the control probe in CI (not just trust TSV)."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTROLS = ROOT / "evals" / "controls"


class TestControls(unittest.TestCase):
    def test_defect_list_pending_human_confirmation(self):
        data = json.loads((CONTROLS / "defects.json").read_text())
        self.assertEqual(data["status"], "PENDING_HUMAN_CONFIRMATION")
        self.assertEqual(len(data["defects"]), 10)

    def test_probe_reruns_green(self):
        proc = subprocess.run(
            [sys.executable, str(CONTROLS / "probe.py")],
            capture_output=True, text=True, timeout=300)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("weak missed 10/10", proc.stdout)
        self.assertIn("strong caught 10/10", proc.stdout)


if __name__ == "__main__":
    unittest.main()

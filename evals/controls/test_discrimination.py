"""NIN-889 tests: re-run the discrimination audit live in a temp dir."""
import json
import tempfile
import unittest
from pathlib import Path

import audit_discrimination

HERE = Path(__file__).resolve().parent


class TestDiscrimination(unittest.TestCase):
    def test_thresholds_preregistered_from_issue(self):
        t = json.loads((HERE / "discrimination-thresholds.json").read_text())
        self.assertTrue(t["preregistered"])
        self.assertEqual(t["weak_at_least_grades_below_strong"], 2)
        self.assertEqual(t["min_defects_reported_or_escaped_mutation"], 8)
        self.assertEqual(t["max_false_positives_per_control"], 1)

    def test_live_audit_meets_thresholds_and_packs_validate(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = audit_discrimination.run(tmp)
            self.assertFalse(result["blind"])
            self.assertEqual(result["status"],
                             "PENDING_HUMAN_CONFIRMATION")
            self.assertGreaterEqual(result["grade_gap"], 2)
            self.assertGreaterEqual(result["defects_reported"], 8)
            for c in result["controls"].values():
                self.assertEqual(c["pack_validate_exit"], 0)
                self.assertLessEqual(c["false_positives"], 1)
            self.assertTrue(result["all_thresholds_met"])
            # Recompute from the pack files, not the runner's summary.
            for suite in ("weak", "strong"):
                pack = json.loads(
                    (Path(tmp) / f"pack-{suite}.json").read_text())
                rows = pack["mutations"]["results"]
                killed = sum(r["result"] == "KILLED" for r in rows)
                self.assertEqual(killed, pack["mutations"]["killed"])
                self.assertEqual(len(rows), 10)


if __name__ == "__main__":
    unittest.main()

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
            self.assertEqual(result["status"], "HUMAN_CONFIRMED")
            self.assertGreaterEqual(result["grade_gap"], 2)
            self.assertGreaterEqual(result["defects_reported"], 8)
            for c in result["controls"].values():
                self.assertEqual(c["pack_validate_exit"], 0)
                # NIN-911: validate output is recorded, not
                # discarded, so a failure is diagnosable.
                self.assertIn("pack_validate_output", c)
                self.assertTrue(c["pack_validate_output"])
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

    def test_validate_pack_captures_invocation_failure(self):
        # NIN-911: exit 2 is an invocation failure (argparse /
        # cannot-open-file), not a validation verdict; the
        # diagnostic output must be captured, not discarded.
        with tempfile.TemporaryDirectory() as tmp:
            stub = Path(tmp) / "report_pack_stub.py"
            stub.write_text(
                "import sys\n"
                "print('usage: stub validate', file=sys.stderr)\n"
                "sys.exit(2)\n")
            code, output = audit_discrimination.validate_pack(
                Path(tmp) / "pack.json", report_pack=stub)
            self.assertEqual(code, 2)
            self.assertIn("usage: stub validate", output)

    def test_validate_pack_ok_absolute_path_and_missing_script(self):
        with tempfile.TemporaryDirectory() as tmp:
            stub = Path(tmp) / "report_pack_stub.py"
            stub.write_text(
                "import sys\n"
                "print('VALID: stub')\n"
                "print(sys.argv[-1])\n")
            # Relative pack path must reach the validator as an
            # absolute path (a dash-leading relative path would
            # be an argparse usage error, exit 2).
            code, output = audit_discrimination.validate_pack(
                Path("pack.json"), report_pack=stub)
            self.assertEqual(code, 0)
            self.assertIn("VALID: stub", output)
            self.assertTrue(Path(output.splitlines()[-1]).is_absolute())
            code, output = audit_discrimination.validate_pack(
                Path(tmp) / "pack.json",
                report_pack=Path(tmp) / "nope.py")
            self.assertEqual(code, 2)
            self.assertIn("not found", output)


if __name__ == "__main__":
    unittest.main()

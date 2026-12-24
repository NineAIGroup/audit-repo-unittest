"""Tests for handback_check (A12 / NIN-892), incl. negative cases."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import handback_check

ROOT = Path(__file__).resolve().parent.parent
GOOD = (ROOT / "templates/examples/handback-example.md").read_text(
    encoding="utf-8")


class HandbackCheckTest(unittest.TestCase):
    def test_example_handback_passes(self):
        result = handback_check.check_handback(GOOD)
        self.assertTrue(result["ok"], result["problems"])
        self.assertEqual(result["proof_level"], "L0")
        self.assertGreaterEqual(result["claim_rows"], 3)

    def test_skill_frontmatter_loadable_and_marked_draft(self):
        skill = (ROOT / "skills/provable-delivery/SKILL.md").read_text(
            encoding="utf-8")
        self.assertTrue(skill.startswith("---\n"))
        front = skill.split("---", 2)[1]
        self.assertIn("name: provable-delivery", front)
        self.assertIn("description:", front)
        self.assertIn("DRAFT-PENDING-PERSONA-APPROVAL", front)
        for gate in ("CP-A", "CP-B", "CP-C", "CP-D", "anchor"):
            self.assertIn(gate, skill)

    def test_missing_limits_fails(self):
        broken = "\n".join(
            ln for ln in GOOD.splitlines()
            if not ln.startswith("Not checked / limits:"))
        result = handback_check.check_handback(broken)
        self.assertFalse(result["ok"])
        self.assertTrue(any("Not checked" in p
                            for p in result["problems"]))

    def test_l1_without_anchor_receipt_fails(self):
        broken = GOOD.replace("proof level L0", "proof level L1")
        result = handback_check.check_handback(broken)
        self.assertFalse(result["ok"])
        self.assertTrue(any("anchor" in p for p in result["problems"]))

    def test_placeholder_and_empty_evidence_cell_fail(self):
        broken = GOOD.replace(
            "Delivered: provable-delivery skill draft + handback "
            "template + handback_check validator",
            "Delivered: <what>")
        self.assertFalse(handback_check.check_handback(broken)["ok"])
        rows = GOOD.replace(
            "| Skill file is the hashed artifact | sha256 "
            "57c97eabe1227d52ee65ed388f94c1add9154a0950ec3b2957f66"
            "cb130d91e7f for skills/provable-delivery/SKILL.md |",
            "| Skill file is the hashed artifact |  |")
        result = handback_check.check_handback(rows)
        self.assertFalse(result["ok"])
        self.assertTrue(any("empty cell" in p
                            for p in result["problems"]))

    def test_deviation_without_record_fails(self):
        broken = GOOD.replace("Deviations: none",
                              "Deviations: CP-B skipped once")
        result = handback_check.check_handback(broken)
        self.assertFalse(result["ok"])

    def test_template_itself_fails_until_filled(self):
        template = (ROOT / "templates/handback.md").read_text(
            encoding="utf-8")
        self.assertFalse(handback_check.check_handback(template)["ok"])


if __name__ == "__main__":
    unittest.main()

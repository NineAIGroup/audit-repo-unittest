#!/usr/bin/env python3
"""Structural tests for the provable-delivery skill (NIN-892).

These check the skill file stays loadable and complete (frontmatter,
gate mapping, handback fields, proof levels). They do not prove
persona adoption — that is pending human approval."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = (ROOT / "skills" / "provable-delivery" / "SKILL.md")
HANDBACK = ROOT / "templates" / "handback.md"


def missing(text, needles):
    return [n for n in needles if n not in text]


class SkillStructureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = SKILL.read_text(encoding="utf-8")
        cls.handback = HANDBACK.read_text(encoding="utf-8")

    def test_frontmatter_loadable_shape(self):
        self.assertTrue(self.skill.startswith("---\n"))
        head = self.skill.split("---", 2)[1]
        self.assertIn("name: provable-delivery", head)
        self.assertIn("description:", head)
        self.assertIn("disable-model-invocation: true", head)

    def test_gate_mapping_present(self):
        self.assertEqual(missing(self.skill, [
            "Plan → CP-A", "Setup → CP-B", "Core → CP-C",
            "Deliverable → CP-D", "Handback + anchor"]), [])

    def test_handback_fields_and_proof_levels(self):
        fields = ["Delivered:", "Verdict:", "Evidence:",
                  "Key numbers:", "Deviations:",
                  "Not checked / limits:",
                  "Next action needed from you:",
                  "L0", "L1", "L2", "bundle sha256"]
        self.assertEqual(missing(self.skill, fields), [])
        self.assertEqual(missing(self.handback, fields), [])

    def test_claim_evidence_and_deviation_formats(self):
        self.assertEqual(missing(self.skill, [
            "Claim–evidence", "Deviation:", "Impact:",
            "Correction:", "silent", "Deviation rate"]), [])
        self.assertIn("Claim–evidence", self.handback)

    def test_draft_status_not_hidden(self):
        self.assertIn("DRAFT", self.skill)
        self.assertIn("pending human approval", self.skill)


if __name__ == "__main__":
    unittest.main()

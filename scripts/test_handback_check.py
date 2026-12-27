"""Tests for handback_check (A12 / NIN-892, lite/full NIN-900).

Includes negative cases: proof level is derived from the anchor
receipt, not trusted from the Verdict line.
"""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import handback_check

ROOT = Path(__file__).resolve().parent.parent
GOOD = (ROOT / "templates/examples/handback-example.md").read_text(
    encoding="utf-8")
BUNDLE_SHA = re.search(r"bundle sha256 ([0-9a-f]{64})", GOOD).group(1)


def _receipt(**overrides):
    receipt = {
        "schema": "anchor-receipt/1.0",
        "proof_level": "L1",
        "bundle_sha256": BUNDLE_SHA,
        "anchors": [{"external": True,
                     "reference": "url=https://example.invalid/anchor/1"}],
    }
    receipt.update(overrides)
    return receipt


def _l1_handback(receipt_token="anchor-receipt.json"):
    """GOOD upgraded to a full-tier L1 claim naming a receipt."""
    text = GOOD.replace("Tier: lite", "Tier: full")
    text = text.replace(
        "Reviewer: none (independence: none, lite L0)",
        "Reviewer: independent reviewer (independence: session)")
    text = text.replace("proof level L0", "proof level L1")
    text = text.replace("anchor none (L0)",
                        f"anchor receipt {receipt_token}")
    return text


class HandbackCheckTest(unittest.TestCase):
    def test_example_handback_passes(self):
        result = handback_check.check_handback(GOOD)
        self.assertTrue(result["ok"], result["problems"])
        self.assertEqual(result["proof_level"], "L0")
        self.assertEqual(result["derived_proof_ceiling"], "L0")
        self.assertEqual(result["tier"], "lite")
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
        for tier in ("lite", "full"):
            self.assertIn(tier, skill)

    def test_adoption_ledger_header_only(self):
        ledger = (ROOT / "docs/provable-delivery-adoption.tsv") \
            .read_text(encoding="utf-8")
        lines = [ln for ln in ledger.splitlines() if ln.strip()]
        self.assertEqual(len(lines), 1, lines)
        self.assertEqual(
            lines[0].split("\t"),
            ["date", "task", "tier", "gates_run", "gates_skipped",
             "deviations_disclosed", "silent_skips", "proof_level",
             "reviewer_independence"])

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
        self.assertEqual(result["derived_proof_ceiling"], "L0")

    def test_l1_with_verifying_receipt_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "anchor-receipt.json").write_text(
                json.dumps(_receipt()), encoding="utf-8")
            result = handback_check.check_handback(
                _l1_handback(), base_dir=tmp)
        self.assertTrue(result["ok"], result["problems"])
        self.assertEqual(result["proof_level"], "L1")
        self.assertEqual(result["derived_proof_ceiling"], "L1")
        self.assertEqual(result["tier"], "full")

    def test_l1_receipt_variants_fail(self):
        variants = {
            "bundle hash mismatch": _receipt(
                bundle_sha256="0" * 64),
            "wrong schema": _receipt(schema="anchor-receipt/9.9"),
            "receipt proof level not L1": _receipt(proof_level="L0"),
            "no anchors": _receipt(anchors=[]),
            "anchor not external": _receipt(anchors=[
                {"external": False, "reference": "local only"}]),
            "anchor reference empty": _receipt(anchors=[
                {"external": True, "reference": "  "}]),
        }
        for name, receipt in variants.items():
            with self.subTest(name=name), \
                    tempfile.TemporaryDirectory() as tmp:
                Path(tmp, "anchor-receipt.json").write_text(
                    json.dumps(receipt), encoding="utf-8")
                result = handback_check.check_handback(
                    _l1_handback(), base_dir=tmp)
                self.assertFalse(result["ok"], name)
                self.assertEqual(result["derived_proof_ceiling"], "L0")

    def test_l1_receipt_missing_or_unparseable_or_url_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = handback_check.check_handback(
                _l1_handback("no-such-receipt-nin900.json"),
                base_dir=tmp)
            self.assertFalse(missing["ok"])
            self.assertTrue(any("not found" in p
                                for p in missing["problems"]))
            Path(tmp, "anchor-receipt.json").write_text(
                "not json", encoding="utf-8")
            unparseable = handback_check.check_handback(
                _l1_handback(), base_dir=tmp)
            self.assertFalse(unparseable["ok"])
            self.assertTrue(any("not parseable" in p
                                for p in unparseable["problems"]))
        url_only = handback_check.check_handback(
            _l1_handback("https://example.invalid/receipt.json"))
        self.assertFalse(url_only["ok"])
        self.assertTrue(any("URL only" in p
                            for p in url_only["problems"]))

    def test_l2_claim_always_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "anchor-receipt.json").write_text(
                json.dumps(_receipt()), encoding="utf-8")
            broken = _l1_handback().replace("proof level L1",
                                            "proof level L2")
            result = handback_check.check_handback(broken, base_dir=tmp)
        self.assertFalse(result["ok"])
        self.assertTrue(any("L2" in p for p in result["problems"]))
        self.assertEqual(result["derived_proof_ceiling"], "L1")

    def test_full_tier_at_l0_fails(self):
        broken = GOOD.replace("Tier: lite", "Tier: full")
        result = handback_check.check_handback(broken)
        self.assertFalse(result["ok"])
        self.assertTrue(any("full tier" in p
                            for p in result["problems"]))

    def test_tier_missing_or_invalid_fails(self):
        missing = "\n".join(
            ln for ln in GOOD.splitlines()
            if not ln.startswith("Tier:"))
        self.assertFalse(handback_check.check_handback(missing)["ok"])
        invalid = GOOD.replace("Tier: lite", "Tier: medium")
        result = handback_check.check_handback(invalid)
        self.assertFalse(result["ok"])
        self.assertTrue(any("Tier" in p for p in result["problems"]))
        no_reason = GOOD.replace(
            "Tier: lite — reason: small reversible internal demo "
            "task (playbook adoption), L0 labelled",
            "Tier: lite")
        self.assertFalse(
            handback_check.check_handback(no_reason)["ok"])

    def test_reviewer_equals_author_fails(self):
        broken = GOOD.replace("Tier: lite", "Tier: full").replace(
            "Reviewer: none (independence: none, lite L0)",
            "Reviewer: A12 adoption demo author "
            "(independence: session)")
        result = handback_check.check_handback(broken)
        self.assertFalse(result["ok"])
        self.assertTrue(any("reviewer != author" in p.lower()
                            for p in result["problems"]))

    def test_decisions_without_owner_fails(self):
        broken = GOOD.replace(" (owner: 陳皮)", "")
        result = handback_check.check_handback(broken)
        self.assertFalse(result["ok"])
        self.assertTrue(any("owner" in p for p in result["problems"]))

    def test_cost_without_number_or_not_checked_fails(self):
        broken = GOOD.replace(
            "Cost: not_checked (demo had no cost ledger)",
            "Cost: unknown")
        result = handback_check.check_handback(broken)
        self.assertFalse(result["ok"])
        self.assertTrue(any("Cost" in p for p in result["problems"]))
        empty = GOOD.replace(
            "Cost: not_checked (demo had no cost ledger)", "Cost:")
        self.assertFalse(handback_check.check_handback(empty)["ok"])

    def test_placeholder_and_empty_evidence_cell_fail(self):
        broken = GOOD.replace(
            "Delivered: provable-delivery skill draft + handback "
            "template + handback_check validator",
            "Delivered: <what>")
        self.assertFalse(handback_check.check_handback(broken)["ok"])
        rows = GOOD.replace(
            "| Skill file is the hashed artifact | sha256 "
            "a87ab36ae75b39fde2e3e993b108952fb3f1edcad90d5d1c273b"
            "a1cb153b426f for skills/provable-delivery/SKILL.md |",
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

    def test_deviations_none_but_records_present_fails(self):
        broken = GOOD + "\nDeviation: CP-B skipped once\n" \
                        "Impact: setup evidence missing\n"
        result = handback_check.check_handback(broken)
        self.assertFalse(result["ok"])
        self.assertTrue(any("Deviations: none" in p
                            for p in result["problems"]))

    def test_template_itself_fails_until_filled(self):
        template = (ROOT / "templates/handback.md").read_text(
            encoding="utf-8")
        self.assertFalse(handback_check.check_handback(template)["ok"])


if __name__ == "__main__":
    unittest.main()

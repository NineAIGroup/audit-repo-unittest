"""Tests for blind_rerun harness (A2 / NIN-890). Synthetic data only:
these prove harness mechanics, not a real blind rerun."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import blind_rerun as br

ROOT = Path(__file__).resolve().parent.parent


def findings(operator, grade="B", score=80, ids=("F1", "F2", "F3"),
             mutations=("M1", "M2")):
    return {"operator": operator, "grade": grade, "score": score,
            "mutations": list(mutations),
            "findings": [{"id": fid, "severity": "P1",
                          "title": fid} for fid in ids]}


class BlindRerunTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.playbook = self.dir / "playbook.md"
        self.playbook.write_text("playbook", encoding="utf-8")
        self.state = br.init_state("op-blind", "op-seq2", "target",
                                   str(self.playbook))

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, name, data):
        path = self.dir / name
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_init_not_run_and_tolerances_preregistered(self):
        self.assertEqual(self.state["status"], "NOT_RUN")
        self.assertEqual(
            self.state["tolerances_preregistered"]
            ["p0p1_overlap_min_pct"], 80.0)
        self.assertTrue(self.state["playbook"]["sha256"])

    def test_same_operator_refused(self):
        with self.assertRaises(ValueError):
            br.init_state("op-x", "op-x", "t", str(self.playbook))

    def test_diff_before_freeze_refused(self):
        with self.assertRaises(ValueError):
            br.diff(self.state, findings("op-seq2"))

    def test_freeze_then_diff_pass_within_tolerances(self):
        path = self._write("blind.json", findings("op-blind"))
        br.freeze(self.state, str(path))
        self.assertEqual(self.state["status"], "FROZEN")
        record = br.diff(self.state, findings("op-seq2", score=83))
        self.assertEqual(record["verdict"], "PASS")
        self.assertEqual(record["checks"]["p0p1_overlap_pct"], 100.0)
        self.assertEqual(record["checks"]["score_delta"], 3)

    def test_second_freeze_and_tamper_refused(self):
        path = self._write("blind.json", findings("op-blind"))
        br.freeze(self.state, str(path))
        with self.assertRaises(ValueError):
            br.freeze(self.state, str(path))
        path.write_text(json.dumps(findings("op-blind", score=99)),
                        encoding="utf-8")
        with self.assertRaises(ValueError):
            br.diff(self.state, findings("op-seq2"))

    def test_low_overlap_and_unclassified_fail(self):
        path = self._write(
            "blind.json",
            findings("op-blind", ids=("F1", "F9", "F10")))
        br.freeze(self.state, str(path))
        record = br.diff(self.state, findings("op-seq2"))
        self.assertEqual(record["verdict"], "FAIL")
        self.assertLess(record["checks"]["p0p1_overlap_pct"], 80)
        self.assertTrue(record["checks"]["unclassified"])
        # Classifying does not rescue overlap below tolerance.
        record = br.diff(
            self.state, findings("op-seq2"),
            {"F2": "missed", "F3": "missed",
             "F9": "false_positive", "F10": "judgement"})
        self.assertEqual(record["verdict"], "FAIL")
        self.assertEqual(record["checks"]["unclassified"], [])

    def test_grade_or_score_outside_tolerance_fails(self):
        path = self._write("blind.json",
                           findings("op-blind", grade="C", score=70))
        br.freeze(self.state, str(path))
        record = br.diff(self.state, findings("op-seq2"))
        self.assertEqual(record["verdict"], "FAIL")
        self.assertFalse(record["checks"]["grade_ok"])
        self.assertFalse(record["checks"]["score_ok"])

    def test_wrong_operator_findings_refused(self):
        path = self._write("blind.json", findings("op-seq2"))
        with self.assertRaises(ValueError):
            br.freeze(self.state, str(path))

    def test_skeleton_shape_validates(self):
        skeleton = json.loads(
            (ROOT / "templates/blind-findings-skeleton.json")
            .read_text(encoding="utf-8"))
        self.assertEqual(br.validate_findings(skeleton, "skel"), [])


if __name__ == "__main__":
    unittest.main()

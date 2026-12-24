"""NIN-888 tests: re-run the probe live; do not trust the table file."""
import json
import unittest
from pathlib import Path

import probe

HERE = Path(__file__).resolve().parent


class TestControls(unittest.TestCase):
    def test_ten_defects_each_occur_once(self):
        defects = json.loads((HERE / "defects.json").read_text())
        self.assertEqual(defects["status"], "PENDING_HUMAN_CONFIRMATION")
        self.assertEqual(len(defects["defects"]), 10)
        app = (HERE / "app.py").read_text()
        for d in defects["defects"]:
            self.assertEqual(app.count(d["old"]), 1, d["id"])

    def test_probe_discriminates_all_ten(self):
        result = probe.probe()
        self.assertEqual(result["baseline_exit"],
                         {"weak": 0, "strong": 0})
        for row in result["rows"]:
            self.assertEqual(row["weak_exit"], 0, row["id"])
            self.assertNotEqual(row["strong_exit"], 0, row["id"])
        self.assertTrue(result["discriminates"])

    def test_suites_same_shape(self):
        import re
        names = {}
        for suite in ("weak", "strong"):
            text = (HERE / suite / "test_app.py").read_text()
            names[suite] = re.findall(r"def (test_\w+)", text)
        self.assertEqual(names["weak"], names["strong"])


if __name__ == "__main__":
    unittest.main()

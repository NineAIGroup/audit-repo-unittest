#!/usr/bin/env python3
"""A1a probe (NIN-888): prove each planted defect exists and that
the weak suite misses it while the strong suite catches it.

For each defect D1-D10: build correct app + only that defect, run
weak/test_app.py (expect PASS = missed) and strong/test_app.py
(expect FAIL = caught). Also: both suites on correct app (expect
PASS), weak on fully-defective app (expect PASS), strong on
fully-defective app (expect FAIL).

Writes evidence/probe-results.tsv; exit 0 only if every expectation
holds. The defect list itself is PENDING human confirmation
(planted-defects.md) -- this probe proves the fixtures behave as
labelled, not that the labels are approved ground truth.
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent


def run_suite(app_src, suite):
    with tempfile.TemporaryDirectory(prefix="a1a-") as td:
        Path(td, "app.py").write_text(app_src)
        shutil.copy(HERE / suite / "test_app.py", Path(td, "test_app.py"))
        proc = subprocess.run(
            [sys.executable, "-m", "unittest", "test_app", "-v"],
            cwd=td, capture_output=True, text=True, timeout=120)
        return proc.returncode, proc.stdout + proc.stderr


def main():
    data = json.loads((HERE / "defects.json").read_text())
    correct = (HERE / "correct" / "app.py").read_text()
    defective = (HERE / "defective" / "app.py").read_text()
    rows = []
    ok = True

    def record(case, suite, expect_pass, code):
        nonlocal ok
        passed = code == 0
        verdict = "OK" if passed == expect_pass else "MISMATCH"
        if verdict != "OK":
            ok = False
        rows.append((case, suite, "PASS" if passed else "FAIL",
                     "PASS" if expect_pass else "FAIL", verdict))
        print(f"{case}\t{suite}\t{'PASS' if passed else 'FAIL'}"
              f"\texpected {'PASS' if expect_pass else 'FAIL'}\t{verdict}")

    for suite in ("weak", "strong"):
        code, _ = run_suite(correct, suite)
        record("correct-app", suite, True, code)
    code, _ = run_suite(defective, "weak")
    record("defective-app(all10)", "weak", True, code)
    code, _ = run_suite(defective, "strong")
    record("defective-app(all10)", "strong", False, code)

    for d in data["defects"]:
        assert correct.count(d["old"]) == 1, d["id"]
        variant = correct.replace(d["old"], d["new"])
        code, _ = run_suite(variant, "weak")
        record(d["id"], "weak", True, code)    # weak misses it
        code, _ = run_suite(variant, "strong")
        record(d["id"], "strong", False, code)  # strong catches it

    out = HERE / "evidence"
    out.mkdir(exist_ok=True)
    tsv = "case\tsuite\tresult\texpected\tverdict\n" + "".join(
        "\t".join(r) + "\n" for r in rows)
    (out / "probe-results.tsv").write_text(tsv)
    missed = sum(1 for r in rows if r[0].startswith("D")
                 and r[1] == "weak" and r[2] == "PASS")
    caught = sum(1 for r in rows if r[0].startswith("D")
                 and r[1] == "strong" and r[2] == "FAIL")
    print(f"weak missed {missed}/10 defects; strong caught {caught}/10")
    print("PROBE OK" if ok else "PROBE MISMATCH")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

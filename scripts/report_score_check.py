#!/usr/bin/env python3
"""Human-report score checker (NIN-899, A9 follow-up).

Machine output already carries rubric_version +
calibration_status; this checker stops a human report from
putting an uncalibrated number in big type on page one while
the label sits in JSON nobody reads.

While calibration is incomplete (uncalibrated or
anchored-provisional), a report FAILS when:
- a score appears in the headline position (first heading or
  first non-empty line): headline is rating + findings;
- a score appears on a line without the rubric_version and
  the calibration label adjacent on the same line;
- a cross-repo comparison claim appears (uncalibrated scores
  must not carry cross-repo comparisons).

Limits, stated plainly: this is regex over text lines, not
semantic proof. It recognises the score shapes in
SCORE_PATTERNS; a score written in an unrecognised shape, split
across lines, or rendered only in an image will not be caught.
Passing this checker does not prove the report is honest; it
only enforces label adjacency and headline position for the
shapes it knows.

Usage:
  report_score_check.py --report report.md \
      --rubric-version auditor-score/0.1-draft \
      --calibration-status uncalibrated
Exit 0 pass, 2 violations or invalid input. Stdlib only.
"""
import argparse
import re
import sys
from pathlib import Path

INCOMPLETE_CALIBRATION = ("uncalibrated", "anchored-provisional")

SCORE_PATTERNS = [
    re.compile(r"overall_score_100\s*[:=]?\s*\d+(?:\.\d+)?"),
    re.compile(r"\bscore\s*[:=]?\s*\d+(?:\.\d+)?\s*(?:/\s*100)?",
               re.IGNORECASE),
    re.compile(r"\b\d+(?:\.\d+)?\s*/\s*100\b"),
    re.compile(r"\d+(?:\.\d+)?\s*分"),
]
COMPARISON_PATTERNS = [
    re.compile(r"cross[- ]repo", re.IGNORECASE),
    re.compile(r"compar\w*\s+(?:to|with|against)\s+(?:\S+\s+){0,3}repo\b",
               re.IGNORECASE),
    re.compile(r"(?:higher|lower|better|worse)\s+than\s+(?:\S+\s+){0,3}repo\b",
               re.IGNORECASE),
    re.compile(r"跨\s*repo\s*(?:比較|对比|對比)"),
]


def _has_score(line):
    return any(p.search(line) for p in SCORE_PATTERNS)


def check_report(text, rubric_version, calibration_status):
    """Return a list of violation strings (empty means pass)."""
    if calibration_status not in INCOMPLETE_CALIBRATION:
        return []
    violations = []
    lines = text.splitlines()
    headline_idx = None
    for i, line in enumerate(lines):
        if line.strip():
            headline_idx = i
            break
    for i, line in enumerate(lines):
        lineno = i + 1
        if _has_score(line):
            if i == headline_idx or line.lstrip().startswith("#"):
                violations.append(
                    f"line {lineno}: score in headline position; "
                    "headline is rating + findings, score is "
                    f"secondary: {line.strip()!r}")
            if rubric_version not in line \
                    or calibration_status not in line:
                violations.append(
                    f"line {lineno}: score without adjacent "
                    f"{rubric_version} + {calibration_status} "
                    f"label on the same line: {line.strip()!r}")
        for pattern in COMPARISON_PATTERNS:
            if pattern.search(line):
                violations.append(
                    f"line {lineno}: cross-repo comparison claim "
                    f"while {calibration_status}: "
                    f"{line.strip()!r}")
                break
    return violations


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", required=True)
    parser.add_argument("--rubric-version", required=True)
    parser.add_argument("--calibration-status", required=True)
    args = parser.parse_args(argv)
    try:
        text = Path(args.report).read_text("utf-8")
    except OSError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    violations = check_report(text, args.rubric_version,
                              args.calibration_status)
    if violations:
        for violation in violations:
            print(f"FAIL: {violation}", file=sys.stderr)
        return 2
    print("OK: no unlabelled/headline score or cross-repo "
          "comparison claim found (regex limits apply)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Enforce a per-file coverage floor from a coverage.py JSON report.

Usage:
  coverage json -o coverage.json
  python3 scripts/coverage_gate.py coverage.json --min 75 \
      scripts/checkpoint_gate.py scripts/report_pack.py

Exit 0 only when every named file is present in the report and its
percent_covered is >= --min. A missing file fails (a module cannot
escape the gate by being omitted from measurement). Stdlib only.
"""
import argparse
import json
import sys
from pathlib import Path


def evaluate(data, required, minimum):
    """Return (ok, lines) for required files at/above minimum."""
    files = data.get("files") if isinstance(data, dict) else None
    if not isinstance(files, dict):
        return False, ["coverage report has no 'files' object"]
    ok = True
    lines = []
    for name in required:
        entry = files.get(name)
        if not isinstance(entry, dict):
            ok = False
            lines.append(f"FAIL {name}: not in coverage report")
            continue
        summary = entry.get("summary") or {}
        pct = summary.get("percent_covered")
        if not isinstance(pct, (int, float)):
            ok = False
            lines.append(f"FAIL {name}: no percent_covered")
        elif pct < minimum:
            ok = False
            lines.append(
                f"FAIL {name}: {pct:.1f}% < {minimum:.1f}% floor")
        else:
            lines.append(
                f"PASS {name}: {pct:.1f}% >= {minimum:.1f}% floor")
    return ok, lines


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", help="coverage.py JSON report")
    parser.add_argument("--min", type=float, required=True,
                        help="minimum percent_covered per file")
    parser.add_argument("files", nargs="+",
                        help="files that must meet the floor")
    args = parser.parse_args(argv)
    try:
        data = json.loads(Path(args.report).read_text())
    except (OSError, ValueError) as exc:
        print(f"FAIL cannot read coverage report: {exc}")
        return 1
    ok, lines = evaluate(data, args.files, args.min)
    for line in lines:
        print(line)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

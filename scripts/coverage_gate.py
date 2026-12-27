#!/usr/bin/env python3
"""Enforce a per-file coverage floor from a coverage.py JSON report.

Usage:
  coverage json -o coverage.json
  python3 scripts/coverage_gate.py coverage.json --min 75 \
      scripts/checkpoint_gate.py scripts/report_pack.py

Exit 0 only when every named file is present in the report and its
percent_covered is >= --min. A missing file fails (a module cannot
escape the gate by being omitted from measurement). Stdlib only.

NIN-904 additions:
- ``--target PCT``: report files below the target (the mds >=90%
  goal) as BELOW-TARGET warnings without failing; the enforced
  floor stays --min until measured coverage proves the target.
- ``--require-if-present FILE`` (repeat): FILE is gated exactly
  like a positional file when it exists on disk, and reported as
  SKIP-ABSENT when it does not (e.g. scripts/score_rubric.py
  before NIN-891 lands). Once the file lands it is gated
  automatically; absence from the coverage *report* still fails.
"""
import argparse
import json
import sys
from pathlib import Path


def evaluate(data, required, minimum, target=None,
             require_if_present=(), exists=None):
    """Return (ok, lines) for required files at/above minimum.

    ``target`` only adds BELOW-TARGET warnings. Files named in
    ``require_if_present`` are gated when ``exists(name)`` (default
    Path(name).is_file) and SKIP-ABSENT otherwise.
    """
    exists = exists or (lambda name: Path(name).is_file())
    required = list(required)
    skipped = []
    for name in require_if_present:
        if exists(name):
            required.append(name)
        else:
            skipped.append(name)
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
            if target is not None and pct < target:
                lines.append(
                    f"BELOW-TARGET {name}: {pct:.1f}% < "
                    f"{target:.1f}% target (warning only; raise "
                    "the floor only on measured coverage)")
    for name in skipped:
        lines.append(
            f"SKIP-ABSENT {name}: not present in this checkout; "
            "gated automatically once it lands")
    return ok, lines


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", help="coverage.py JSON report")
    parser.add_argument("--min", type=float, required=True,
                        help="minimum percent_covered per file")
    parser.add_argument("--target", type=float, default=None,
                        help="warn (not fail) below this percent")
    parser.add_argument("--require-if-present", action="append",
                        default=[], metavar="FILE",
                        help="gate FILE if it exists on disk; "
                             "SKIP-ABSENT otherwise (repeat)")
    parser.add_argument("files", nargs="+",
                        help="files that must meet the floor")
    args = parser.parse_args(argv)
    try:
        data = json.loads(Path(args.report).read_text())
    except (OSError, ValueError) as exc:
        print(f"FAIL cannot read coverage report: {exc}")
        return 1
    ok, lines = evaluate(data, args.files, args.min,
                         target=args.target,
                         require_if_present=args.require_if_present)
    for line in lines:
        print(line)
    return 0 if ok else 1



def _warn_direct_invocation():
    """Warn when run directly instead of through auditctl (NIN-904).

    Direct execution bypasses auditctl preflight; it is not a
    security boundary (the env marker is spoofable), but the
    bypass must never be silent. auditctl sets AUDITCTL_WRAPPED=1
    for wrapped commands; importing this module never warns.
    """
    import os
    if os.environ.get("AUDITCTL_WRAPPED") != "1":
        print("WARNING: direct invocation bypasses auditctl "
              "preflight; use scripts/auditctl.py (see "
              "docs/auditctl-contract.md)", file=sys.stderr)


if __name__ == "__main__":
    _warn_direct_invocation()
    sys.exit(main())

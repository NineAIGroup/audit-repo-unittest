#!/usr/bin/env python3
"""Validate a provable-delivery handback (A12 / NIN-892).

Deterministic completeness check, not a truth check: every mandatory
field present and non-placeholder, proof level declared, L1/L2 claims
carry an anchor receipt, claim-evidence table present with no empty
evidence cell, deviations either "none" or recorded. Exit 0 = the
handback is structurally complete; exit 1 lists every problem.

Usage: handback_check.py HANDBACK.md [--json]
Stdlib only, no network.
"""
import argparse
import json
import re
import sys
from pathlib import Path

FIELDS = ["Delivered", "Verdict", "Evidence", "Key numbers",
          "Deviations", "Not checked / limits",
          "Next action needed from you"]
PLACEHOLDER_RE = re.compile(r"<[^>]+>|\bTODO\b|\bTBD\b")
PROOF_RE = re.compile(r"proof level\s*(L[012])\b", re.IGNORECASE)
SHA_RE = re.compile(r"sha256\s*[: ]?\s*([0-9a-f]{64})\b", re.IGNORECASE)


def _field_values(text):
    values = {}
    for line in text.splitlines():
        for field in FIELDS:
            if line.startswith(field + ":"):
                values[field] = line[len(field) + 1:].strip()
    return values


def _claim_rows(text):
    rows, in_table = [], False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("|") and "Claim" in stripped \
                and "Evidence" in stripped:
            in_table = True
            continue
        if in_table:
            if not stripped.startswith("|"):
                break
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if all(set(c) <= set("-: ") for c in cells):
                continue  # separator row
            rows.append(cells)
    return rows


def check_handback(text):
    problems = []
    values = _field_values(text)
    for field in FIELDS:
        value = values.get(field)
        if value is None:
            problems.append(f"missing field: {field}:")
        elif not value:
            problems.append(f"empty field: {field}:")
        elif PLACEHOLDER_RE.search(value):
            problems.append(f"placeholder left in field: {field}:")
    verdict = values.get("Verdict", "")
    match = PROOF_RE.search(verdict)
    proof_level = match.group(1).upper() if match else None
    if not proof_level:
        problems.append("Verdict must declare 'proof level L0|L1|L2'")
    evidence = values.get("Evidence", "")
    if evidence and not SHA_RE.search(evidence):
        problems.append("Evidence must carry 'bundle sha256 <64-hex>'")
    if proof_level in ("L1", "L2"):
        anchor = re.search(r"anchor\s*[: ]?\s*(\S+)", evidence,
                           re.IGNORECASE)
        if not anchor or anchor.group(1).lower().startswith("none"):
            problems.append(
                f"proof level {proof_level} claimed but no anchor "
                "receipt in Evidence (L1/L2 without receipt is L0)")
    deviations = values.get("Deviations", "")
    if deviations and deviations.lower() not in ("none", "none."):
        if "Deviation:" not in text or "Impact:" not in text:
            problems.append(
                "Deviations listed but no Deviation:/Impact: record")
    rows = _claim_rows(text)
    if not rows:
        problems.append("claim-evidence table missing or has no rows")
    for i, cells in enumerate(rows, 1):
        if len(cells) < 3 or not cells[0] or not cells[1] \
                or not cells[2]:
            problems.append(
                f"claim-evidence row {i} has an empty cell "
                "(claim, evidence and independent check all required)")
        elif PLACEHOLDER_RE.search(" ".join(cells)):
            problems.append(
                f"claim-evidence row {i} still has placeholder text")
    return {"ok": not problems, "proof_level": proof_level,
            "fields_present": sorted(values), "claim_rows": len(rows),
            "problems": problems}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("handback", help="handback markdown file")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    path = Path(args.handback)
    if not path.is_file():
        print(f"ERROR: {path} is not a file", file=sys.stderr)
        return 2
    result = check_handback(path.read_text(encoding="utf-8"))
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    elif result["ok"]:
        print(f"handback OK: proof level {result['proof_level']}, "
              f"{result['claim_rows']} claim-evidence row(s)")
    else:
        for problem in result["problems"]:
            print(f"FAIL: {problem}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

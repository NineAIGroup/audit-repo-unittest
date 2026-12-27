#!/usr/bin/env python3
"""Validate a provable-delivery handback (A12 / NIN-892, NIN-900).

Deterministic check, not a truth check on the work itself: every
mandatory field present and non-placeholder, tier / reviewer /
task-anchor / cost / decisions fields well-formed, claim-evidence
table present with no empty evidence cell, deviations either "none"
(with no Deviation records) or recorded.

Proof level is derived, not trusted: the claimed level must not
exceed the ceiling the evidence supports. L0 needs no receipt. L1
requires a local anchor receipt named in Evidence as
``anchor receipt <path>`` (resolved relative to the handback
file's directory, then the working directory); the receipt is
parsed and must carry schema ``anchor-receipt/1.0``, proof level
L1, a ``bundle_sha256`` equal to the Evidence bundle sha256, and at
least one external anchor with a non-empty reference. A receipt URL
alone cannot be verified offline and does not support L1. L2 is
design-only (NIN-894): the current receipt schema derives at most
L1, so an L2 claim always fails until an L2 schema lands. Full
tier at L0 also fails; lite tier may claim L0, labelled.

Exit 0 = structurally complete and proof claim supported; exit 1
lists every problem. ``--json`` reports ``derived_proof_ceiling``
next to the claimed ``proof_level``.

Usage: handback_check.py HANDBACK.md [--json]
Stdlib only, no network.
"""
import argparse
import json
import re
import sys
from pathlib import Path

FIELDS = ["Delivered", "Tier", "Author", "Reviewer", "Task anchor",
          "Verdict", "Evidence", "Key numbers", "Cost", "Deviations",
          "Decisions needed", "Not checked / limits",
          "Next action needed from you"]
PLACEHOLDER_RE = re.compile(r"<[^>]+>|\bTODO\b|\bTBD\b")
PROOF_RE = re.compile(r"proof level\s*(L[012])\b", re.IGNORECASE)
SHA_RE = re.compile(r"sha256\s*[: ]?\s*([0-9a-f]{64})\b", re.IGNORECASE)
TIER_RE = re.compile(r"^(lite|full)\b.*?reason:\s*(\S.*)$",
                     re.IGNORECASE)
REVIEWER_RE = re.compile(
    r"^(.+?)\s*\(independence:\s*(none|session|model|vendor|human)\b",
    re.IGNORECASE)
RECEIPT_RE = re.compile(r"anchor receipt\s+(\S+)", re.IGNORECASE)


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


def _check_tier(values, problems):
    raw = values.get("Tier", "")
    if not raw or PLACEHOLDER_RE.search(raw):
        return None  # missing/empty/placeholder already reported
    match = TIER_RE.search(raw)
    if not match:
        problems.append(
            "Tier must be 'lite' or 'full' with a reason: "
            "'Tier: lite|full — reason: <why this tier>'")
        return None
    return match.group(1).lower()


def _check_reviewer(values, tier, problems):
    raw = values.get("Reviewer", "")
    if not raw or PLACEHOLDER_RE.search(raw):
        return
    match = REVIEWER_RE.search(raw)
    if not match:
        problems.append(
            "Reviewer must name identity and independence: "
            "'Reviewer: <identity> (independence: "
            "none|session|model|vendor|human)'")
        return
    identity = match.group(1).strip()
    independence = match.group(2).lower()
    if identity.lower() == "none" and independence != "none":
        problems.append(
            "Reviewer identity is 'none' but independence is "
            f"'{independence}'; name the reviewer or use "
            "independence: none")
    author = values.get("Author", "").strip()
    if independence != "none" and author \
            and identity.lower() == author.lower():
        problems.append(
            "Reviewer identity equals Author identity; independent "
            "review requires reviewer != author")
    if tier == "full" and (independence == "none"
                           or identity.lower() == "none"):
        problems.append(
            "full tier requires a reviewer with independence "
            "at least 'session' (independence: none is lite only)")


def _check_task_anchor(values, problems):
    raw = values.get("Task anchor", "")
    if not raw or PLACEHOLDER_RE.search(raw):
        return
    issue = re.search(r"\bissue\s+(\S+)", raw, re.IGNORECASE)
    if not issue or not re.fullmatch(
            r"[A-Z]+-\d+|https?://\S+", issue.group(1)):
        problems.append(
            "Task anchor must carry 'issue <ID or URL>'")
    pr = re.search(r"\bPR\s+(#\d+|https?://\S+|none\b.*)",
                   raw, re.IGNORECASE)
    if not pr:
        problems.append(
            "Task anchor must carry 'PR <#n or URL, or none (reason)>'")
    elif pr.group(1).lower().startswith("none") and not re.search(
            r"none\s*(\([^)]+\)|—\s*\S.*|-\s*\S.*)",
            pr.group(1), re.IGNORECASE):
        problems.append(
            "Task anchor 'PR none' must state the reason: "
            "'PR none (<reason>)'")
    for label in ("base", "head"):
        if not re.search(r"\b" + label + r"\s+[0-9a-f]{7,64}\b",
                         raw, re.IGNORECASE):
            problems.append(
                f"Task anchor must carry '{label} <commit sha>' "
                "(7-64 hex)")


def _check_cost_and_decisions(values, problems):
    cost = values.get("Cost", "")
    if cost and not PLACEHOLDER_RE.search(cost):
        if "not_checked" not in cost.lower() \
                and not re.search(r"\d", cost):
            problems.append(
                "Cost must carry a number with unit / ledger "
                "reference, or 'not_checked (reason)'; never blank "
                "or guessed")
    decisions = values.get("Decisions needed", "")
    if decisions and not PLACEHOLDER_RE.search(decisions) \
            and decisions.lower() not in ("none", "none."):
        if not re.search(r"owner:\s*\S", decisions, re.IGNORECASE):
            problems.append(
                "Decisions needed must name an owner per decision: "
                "'<decision> (owner: <name>)'")


def _receipt_ceiling(evidence, bundle_sha, base_dir, problems):
    """Return derived proof ceiling ('L0' or 'L1').

    Validates the anchor receipt whenever Evidence names one, so a
    bogus receipt fails even under a conservative L0 claim.
    """
    match = RECEIPT_RE.search(evidence)
    if not match:
        return "L0", False
    token = match.group(1).rstrip("·,;)")
    if token.lower().startswith(("http://", "https://")):
        problems.append(
            "anchor receipt is a URL only; a URL cannot be verified "
            "offline and does not support proof level L1 — attach "
            "the local receipt file ('anchor receipt <path>') or "
            "claim L0")
        return "L0", True
    candidates = []
    path = Path(token)
    if path.is_absolute():
        candidates.append(path)
    else:
        if base_dir is not None:
            candidates.append(Path(base_dir) / path)
        candidates.append(Path.cwd() / path)
    receipt_path = next((c for c in candidates if c.is_file()), None)
    if receipt_path is None:
        problems.append(
            f"anchor receipt file not found: {token} (resolved "
            "relative to the handback file's directory, then the "
            "working directory)")
        return "L0", True
    try:
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        problems.append(
            f"anchor receipt {token} is not parseable JSON: {exc}")
        return "L0", True
    if not isinstance(receipt, dict):
        problems.append(f"anchor receipt {token} is not a JSON object")
        return "L0", True
    valid = True
    if receipt.get("schema") != "anchor-receipt/1.0":
        problems.append(
            "anchor receipt schema must be 'anchor-receipt/1.0', "
            f"got {receipt.get('schema')!r}")
        valid = False
    if receipt.get("proof_level") != "L1":
        problems.append(
            "anchor receipt proof_level must be 'L1', "
            f"got {receipt.get('proof_level')!r}")
        valid = False
    receipt_sha = receipt.get("bundle_sha256")
    if not isinstance(receipt_sha, str) or not bundle_sha \
            or receipt_sha.lower() != bundle_sha.lower():
        problems.append(
            "anchor receipt bundle_sha256 does not match the "
            "Evidence bundle sha256")
        valid = False
    anchors = receipt.get("anchors")
    if not isinstance(anchors, list) or not anchors or not any(
            isinstance(a, dict) and a.get("external") is True
            and isinstance(a.get("reference"), str)
            and a["reference"].strip() for a in anchors):
        problems.append(
            "anchor receipt must carry at least one external anchor "
            "with a non-empty reference")
        valid = False
    return ("L1" if valid else "L0"), True


def check_handback(text, base_dir=None):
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
    tier = _check_tier(values, problems)
    _check_reviewer(values, tier, problems)
    _check_task_anchor(values, problems)
    _check_cost_and_decisions(values, problems)
    verdict = values.get("Verdict", "")
    match = PROOF_RE.search(verdict)
    proof_level = match.group(1).upper() if match else None
    if not proof_level:
        problems.append("Verdict must declare 'proof level L0|L1|L2'")
    evidence = values.get("Evidence", "")
    sha_match = SHA_RE.search(evidence) if evidence else None
    bundle_sha = sha_match.group(1) if sha_match else None
    if evidence and not bundle_sha:
        problems.append("Evidence must carry 'bundle sha256 <64-hex>'")
    ceiling, receipt_named = _receipt_ceiling(
        evidence, bundle_sha, base_dir, problems)
    if proof_level == "L1" and ceiling != "L1":
        if not receipt_named:
            problems.append(
                "proof level L1 claimed but no local anchor receipt "
                "in Evidence ('anchor receipt <path>'); without a "
                "parseable receipt whose bundle hash matches, the "
                "derived ceiling is L0 — attach the receipt or "
                "claim L0")
        else:
            problems.append(
                "proof level L1 claimed but the anchor receipt does "
                "not verify (see above); derived ceiling is L0")
    if proof_level == "L2":
        problems.append(
            "proof level L2 claimed but anchor-receipt/1.0 derives "
            "at most L1; L2 is design-only until an L2 receipt "
            "schema lands — claim at most L1")
    if tier == "full" and proof_level == "L0":
        problems.append(
            "full tier requires proof level L1 or above; L0 is "
            "lite only")
    deviations = values.get("Deviations", "")
    has_record = "Deviation:" in text or "Impact:" in text
    if deviations and deviations.lower() in ("none", "none."):
        if has_record:
            problems.append(
                "Deviations: none but Deviation/Impact records are "
                "present; list the deviations or delete the records")
    elif deviations and not has_record:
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
            "derived_proof_ceiling": ceiling, "tier": tier,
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
    result = check_handback(path.read_text(encoding="utf-8"),
                            base_dir=path.parent)
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    elif result["ok"]:
        print(f"handback OK: proof level {result['proof_level']} "
              f"(derived ceiling {result['derived_proof_ceiling']}), "
              f"{result['claim_rows']} claim-evidence row(s)")
    else:
        for problem in result["problems"]:
            print(f"FAIL: {problem}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""A9 versioned score rubric CLI (NIN-891, revised NIN-899).

Draft rubric auditor-score/0.1-draft, pending 陳皮批. It becomes
1.0 only after 陳皮 approves weights/bands as a starting point;
calibration_status stays uncalibrated until anchor points are
scored, and may then rise at most to anchored-provisional (the
weak/strong/atcp-poc three points are sanity anchors, not
statistical calibration). Approving the rubric and calibrating
it are separate decisions.

The agent no longer supplies a bare category pct. Per category
it supplies a deduction ledger: entries {rule, points, evidence}
against the per-category deduction/anchor table in the rubric
config. This CLI computes pct = max(0, 100 - sum(points)), so
two operators' pcts differ only through recorded deductions,
not through unrecorded judgement. A category that was not
checked is declared {not_checked: true, reason: ...}; the
output is then score_status=incomplete with overall/band null
and no silent renormalisation of the denominator.

open_p0 and ci_present are derived from evidence, not trusted
as self-reported booleans: open_p0 from findings (severity P0,
status open), ci_present from non-empty ci_evidence. Caller
booleans contradicting the derivation are refused.

Fail-closed rules:
- rubric_version + calibration_status required; calibration
  status must be in allowed_calibration_statuses (uncalibrated
  or anchored-provisional in this draft; calibrated refused);
- input must declare the pre-registered rubric_version;
- every category exactly once; unknown/missing refused;
- bare pct/points refused; ledger rules must exist, points in
  (0, cap], every deduction carries an evidence reference;
- evidence refs are strings or {ref, sha256?, path?}; when a
  local path is supplied it must exist and match sha256 if
  given. Refs without a path are recorded, not verified
  against a pack (that binding is A11 scope).

Output always carries rubric_version, calibration_status and
score_is_gate_basis=false. Headline rule: rating + findings
first, numeric score secondary (docs/a9-score-rubric.md),
enforced on human reports by scripts/report_score_check.py.

Usage:
  score_rubric.py --rubric templates/score-rubric.v1.json \
      --input categories.json [--out score.json]

Input shape:
  {"rubric_version": "auditor-score/0.1-draft",
   "findings": [{"severity": "P0", "status": "open",
                 "evidence": "pack/findings.json"}],
   "ci_evidence": [{"ref": "ci/run-123", "sha256": "..."}],
   "categories": [
     {"id": "baseline_stability",
      "ledger": [{"rule": "insufficient_repeat_runs",
                  "points": 5, "evidence": "pack/baseline.log"}],
      "evidence": "pack/baseline.log"},
     {"id": "coverage", "not_checked": true,
      "reason": "no coverage tool for this runtime"}]}
Exit 0 on success, 2 on invalid input. Stdlib only.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ALLOWED_CALIBRATION = ("uncalibrated", "anchored-provisional")


class ScoreError(ValueError):
    pass


def _num(value, label):
    if not isinstance(value, (int, float)) \
            or isinstance(value, bool):
        raise ScoreError(f"{label} must be a number")
    return float(value)


def validate_evidence(evidence, label):
    """Normalise an evidence reference; verify local path/hash.

    Accepts a non-empty string or {ref, sha256?, path?}. A ref
    without a path is recorded only: existence/hash against a
    pack is not verified here (A11 scope, documented limit).
    """
    if isinstance(evidence, str):
        if not evidence.strip():
            raise ScoreError(f"{label}: empty evidence reference")
        return {"ref": evidence}
    if not isinstance(evidence, dict) \
            or not str(evidence.get("ref") or "").strip():
        raise ScoreError(f"{label}: evidence needs a ref")
    out = {"ref": evidence["ref"]}
    if evidence.get("sha256"):
        out["sha256"] = evidence["sha256"]
    if evidence.get("path"):
        path = Path(evidence["path"])
        if not path.is_file():
            raise ScoreError(
                f"{label}: evidence path not found: {path}")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if out.get("sha256") and out["sha256"] != digest:
            raise ScoreError(
                f"{label}: evidence sha256 mismatch for {path}")
        out["path"] = str(path)
        out["sha256_verified"] = digest
    return out


def validate_rubric(rubric):
    if not isinstance(rubric, dict):
        raise ScoreError("rubric must be a JSON object")
    for field in ("rubric_version", "calibration_status",
                  "categories", "overall_bands"):
        if not rubric.get(field):
            raise ScoreError(f"rubric missing {field}")
    allowed = rubric.get("allowed_calibration_statuses") \
        or list(ALLOWED_CALIBRATION)
    if rubric["calibration_status"] not in allowed:
        raise ScoreError(
            f"calibration_status {rubric['calibration_status']!r} "
            f"not allowed in this draft {allowed}; three anchor "
            "points reach at most anchored-provisional, never "
            "directly calibrated")
    ids = [c.get("id") for c in rubric["categories"]]
    if len(ids) != len(set(ids)) or not all(ids):
        raise ScoreError("rubric category ids must be unique/nonempty")
    for c in rubric["categories"]:
        if _num(c.get("weight"), f"weight {c.get('id')}") <= 0:
            raise ScoreError(f"category {c['id']} weight must be > 0")
        rules = c.get("deduction_rules")
        if not rules:
            raise ScoreError(
                f"category {c['id']} has no deduction_rules table")
        rule_ids = [r.get("id") for r in rules]
        if len(rule_ids) != len(set(rule_ids)) or not all(rule_ids):
            raise ScoreError(
                f"category {c['id']} deduction rule ids must be "
                "unique/nonempty")
        for r in rules:
            if _num(r.get("cap"), f"cap {r.get('id')}") <= 0:
                raise ScoreError(f"rule {r['id']} cap must be > 0")
        anchors = c.get("anchors") or {}
        if not anchors.get("around_80") \
                or not anchors.get("around_50"):
            raise ScoreError(
                f"category {c['id']} needs around_80/around_50 "
                "anchor text")
    return rubric


def derive_gate_inputs(payload):
    """Derive open_p0 / ci_present from evidence, fail-closed."""
    findings = payload.get("findings")
    if not isinstance(findings, list):
        raise ScoreError(
            "input needs findings list (may be empty); open_p0 "
            "is derived from it, not self-reported")
    open_p0 = False
    for i, finding in enumerate(findings):
        if not isinstance(finding, dict) \
                or not finding.get("severity") \
                or not finding.get("status"):
            raise ScoreError(
                f"findings[{i}] needs severity and status")
        validate_evidence(finding.get("evidence"),
                          f"findings[{i}]")
        if str(finding["severity"]).upper() == "P0" \
                and str(finding["status"]).lower() == "open":
            open_p0 = True
    ci_evidence = payload.get("ci_evidence")
    if not isinstance(ci_evidence, list):
        raise ScoreError(
            "input needs ci_evidence list (may be empty); "
            "ci_present is derived from it, not self-reported")
    for i, entry in enumerate(ci_evidence):
        validate_evidence(entry, f"ci_evidence[{i}]")
    ci_present = bool(ci_evidence)
    for field, derived in (("open_p0", open_p0),
                           ("ci_present", ci_present)):
        if field in payload and bool(payload[field]) != derived:
            raise ScoreError(
                f"caller {field}={payload[field]!r} contradicts "
                f"evidence-derived {derived}; fix the evidence, "
                "not the boolean")
    return open_p0, ci_present


def category_pct(cat, entry):
    """Compute pct from the deduction ledger; refuse bare pct."""
    if "pct" in entry or "points" in entry:
        raise ScoreError(
            f"category {cat['id']}: bare pct/points refused; "
            "supply a deduction ledger against the rubric "
            "deduction/anchor table")
    ledger = entry.get("ledger")
    if not isinstance(ledger, list):
        raise ScoreError(
            f"category {cat['id']} needs a ledger list "
            "(empty list means no deductions, pct 100)")
    rules = {r["id"]: r for r in cat["deduction_rules"]}
    total, rows = 0.0, []
    for i, item in enumerate(ledger):
        if not isinstance(item, dict) or not item.get("rule"):
            raise ScoreError(
                f"category {cat['id']} ledger[{i}] needs a rule")
        rule = rules.get(item["rule"])
        if rule is None:
            raise ScoreError(
                f"category {cat['id']}: unknown deduction rule "
                f"{item['rule']!r}; known: {sorted(rules)}")
        points = _num(item.get("points"),
                      f"{cat['id']}/{item['rule']} points")
        if points <= 0 or points > float(rule["cap"]):
            raise ScoreError(
                f"category {cat['id']} rule {item['rule']}: "
                f"points {points} outside (0, cap {rule['cap']}]")
        evidence = validate_evidence(
            item.get("evidence"),
            f"category {cat['id']} ledger[{i}]")
        total += points
        rows.append({"rule": item["rule"], "points": points,
                     "evidence": evidence})
    return max(0.0, 100.0 - total), rows


def compute_score(rubric, payload):
    validate_rubric(rubric)
    if not isinstance(payload, dict):
        raise ScoreError("input must be a JSON object")
    if payload.get("rubric_version") != rubric["rubric_version"]:
        raise ScoreError(
            f"input rubric_version {payload.get('rubric_version')!r} "
            f"!= rubric {rubric['rubric_version']!r}; rescore under "
            "the pre-registered version or record a deviation")
    open_p0, ci_present = derive_gate_inputs(payload)
    supplied = {}
    for entry in payload.get("categories") or []:
        cid = entry.get("id") if isinstance(entry, dict) else None
        if not cid:
            raise ScoreError("every category entry needs an id")
        if cid in supplied:
            raise ScoreError(f"duplicate category {cid}")
        supplied[cid] = entry
    known = {c["id"] for c in rubric["categories"]}
    unknown = sorted(set(supplied) - known)
    missing = sorted(known - set(supplied))
    if unknown:
        raise ScoreError(f"unknown categories: {unknown}")
    if missing:
        raise ScoreError(
            f"missing categories: {missing} (declare not_checked "
            "with a reason instead of omitting or inventing pct)")

    thresholds = rubric.get("category_status_thresholds") or {}
    pass_min = thresholds.get("pass_min_pct", 80)
    warn_min = thresholds.get("warn_min_pct", 50)
    rows, excluded, caps = [], [], []
    total_points, total_weight = 0.0, 0.0
    suite_points, suite_weight = 0.0, 0.0
    for cat in rubric["categories"]:
        entry, weight = supplied[cat["id"]], float(cat["weight"])
        if entry.get("not_checked"):
            reason = str(entry.get("reason") or "").strip()
            if not reason:
                raise ScoreError(
                    f"category {cat['id']} not_checked needs a "
                    "reason")
            if "ledger" in entry or "pct" in entry \
                    or "points" in entry:
                raise ScoreError(
                    f"category {cat['id']}: not_checked cannot "
                    "also carry ledger/pct/points")
            excluded.append({"id": cat["id"], "reason": reason})
            rows.append({"id": cat["id"], "weight": weight,
                         "pct": None, "points": None,
                         "status": "not_checked",
                         "reason": reason})
            continue
        evidence = validate_evidence(
            entry.get("evidence"), f"category {cat['id']}")
        pct, ledger = category_pct(cat, entry)
        points = weight * pct / 100.0
        status = ("pass" if pct >= pass_min
                  else "warn" if pct >= warn_min else "fail")
        if cat.get("gate_critical") and pct < warn_min:
            caps.append(f"gate_critical_below_50pct:{cat['id']}")
        rows.append({"id": cat["id"], "weight": weight,
                     "pct": round(pct, 2),
                     "points": round(points, 2),
                     "status": status,
                     "pct_source": "deduction_ledger",
                     "ledger": ledger,
                     "evidence": evidence})
        total_points += points
        total_weight += weight
        if not cat.get("exclude_from_suite_quality"):
            suite_points += points
            suite_weight += weight
    if open_p0:
        caps.append("open_p0")
    if not ci_present:
        caps.append("missing_ci")

    incomplete = bool(excluded)
    if incomplete:
        # No band, no overall, no renormalised denominator:
        # an incomplete score is not comparable to complete ones.
        overall = suite = band = None
    else:
        overall = 100.0 * total_points / total_weight
        suite = (100.0 * suite_points / suite_weight
                 if suite_weight else None)
        band = None
        for b in sorted(rubric["overall_bands"],
                        key=lambda x: -x["min"]):
            if overall >= b["min"]:
                band = b["label"]
                break
    return {
        "tool": "score_rubric (NIN-891 A9, 0.1-draft)",
        "rubric_version": rubric["rubric_version"],
        "rubric_status": rubric.get("status"),
        "calibration_status": rubric["calibration_status"],
        "score_is_gate_basis": False,
        "headline_rule": rubric.get("headline_rule"),
        "score_status": "incomplete" if incomplete else "complete",
        "excluded_categories": excluded,
        "derived_gate_inputs": {"open_p0": open_p0,
                                "ci_present": ci_present},
        "categories": rows,
        "overall_score_100": (round(overall, 1)
                              if overall is not None else None),
        "suite_quality_score_100": (round(suite, 1)
                                    if suite is not None else None),
        "band": band,
        "gate_readiness": ("not_ready" if caps
                           else "incomplete" if incomplete
                           else "no_cap_triggered"),
        "caps_triggered": caps,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rubric", required=True)
    parser.add_argument("--input", required=True)
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    try:
        rubric = json.loads(Path(args.rubric).read_text("utf-8"))
        payload = json.loads(Path(args.input).read_text("utf-8"))
        result = compute_score(rubric, payload)
    except (ScoreError, OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    text = json.dumps(result, indent=2, ensure_ascii=False)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())

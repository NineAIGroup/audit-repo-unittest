#!/usr/bin/env python3
"""A9 versioned score rubric CLI (NIN-891) — DRAFT, pending 陳皮批.

The agent supplies category evidence (pct or points + evidence
reference per category); this CLI does all arithmetic from a
versioned rubric config, so a score can be recomputed from packed
inputs alone and never hand-calculated in prose. This is the
`auditctl score` computation as a standalone module; wiring it as
an auditctl subcommand is a follow-up once the A4b state machine
lands (kept separate here to avoid touching auditctl.py).

Fail-closed rules:
- rubric must carry rubric_version + calibration_status;
- input must declare the same rubric_version it was scored under
  (pre-registered at plan stage; a mismatch is an error, not a
  silent rescore);
- every rubric category must be present exactly once, with an
  evidence reference; unknown categories are refused;
- pct in [0, 100], points in [0, weight]; not both inconsistent.

Output always carries rubric_version, calibration_status and
score_is_gate_basis=false. Headline rule: rating + findings first,
numeric score secondary (docs/a9-score-rubric.md).

Usage:
  score_rubric.py --rubric templates/score-rubric.v1.json \
      --input categories.json [--out score.json]

Input shape:
  {"rubric_version": "auditor-score/1.0",
   "open_p0": false, "ci_present": true,
   "categories": [{"id": "baseline_stability", "pct": 95,
                   "evidence": "pack/baseline.log"}, ...]}
  (or "points": 19 instead of "pct")
Exit 0 on success, 2 on invalid input. Stdlib only.
"""
import argparse
import json
import sys
from pathlib import Path


class ScoreError(ValueError):
    pass


def _num(value, label):
    if not isinstance(value, (int, float)) \
            or isinstance(value, bool):
        raise ScoreError(f"{label} must be a number")
    return float(value)


def validate_rubric(rubric):
    if not isinstance(rubric, dict):
        raise ScoreError("rubric must be a JSON object")
    for field in ("rubric_version", "calibration_status",
                  "categories", "overall_bands"):
        if not rubric.get(field):
            raise ScoreError(f"rubric missing {field}")
    ids = [c.get("id") for c in rubric["categories"]]
    if len(ids) != len(set(ids)) or not all(ids):
        raise ScoreError("rubric category ids must be unique/nonempty")
    for c in rubric["categories"]:
        if _num(c.get("weight"), f"weight {c.get('id')}") <= 0:
            raise ScoreError(f"category {c['id']} weight must be > 0")
    return rubric


def compute_score(rubric, payload):
    validate_rubric(rubric)
    if not isinstance(payload, dict):
        raise ScoreError("input must be a JSON object")
    if payload.get("rubric_version") != rubric["rubric_version"]:
        raise ScoreError(
            f"input rubric_version {payload.get('rubric_version')!r} "
            f"!= rubric {rubric['rubric_version']!r}; rescore under "
            "the pre-registered version or record a deviation")
    supplied = {}
    for entry in payload.get("categories") or []:
        cid = entry.get("id") if isinstance(entry, dict) else None
        if not cid:
            raise ScoreError("every category entry needs an id")
        if cid in supplied:
            raise ScoreError(f"duplicate category {cid}")
        if not entry.get("evidence"):
            raise ScoreError(
                f"category {cid} has no evidence reference; "
                "agent supplies evidence, CLI does arithmetic")
        supplied[cid] = entry
    known = {c["id"] for c in rubric["categories"]}
    unknown = sorted(set(supplied) - known)
    missing = sorted(known - set(supplied))
    if unknown:
        raise ScoreError(f"unknown categories: {unknown}")
    if missing:
        raise ScoreError(f"missing categories: {missing}")

    thresholds = rubric.get("category_status_thresholds") or {}
    pass_min = thresholds.get("pass_min_pct", 80)
    warn_min = thresholds.get("warn_min_pct", 50)
    rows, total_points, total_weight = [], 0.0, 0.0
    suite_points, suite_weight = 0.0, 0.0
    caps = []
    for cat in rubric["categories"]:
        entry, weight = supplied[cat["id"]], float(cat["weight"])
        if "points" in entry and "pct" in entry:
            points = _num(entry["points"], cat["id"])
            pct = _num(entry["pct"], cat["id"])
            if abs(points - weight * pct / 100.0) > 0.51:
                raise ScoreError(
                    f"category {cat['id']}: points {points} and "
                    f"pct {pct} disagree for weight {weight}")
        elif "points" in entry:
            points = _num(entry["points"], cat["id"])
            pct = 100.0 * points / weight
        elif "pct" in entry:
            pct = _num(entry["pct"], cat["id"])
            points = weight * pct / 100.0
        else:
            raise ScoreError(
                f"category {cat['id']} needs pct or points")
        if not 0.0 <= pct <= 100.0 or not 0.0 <= points <= weight:
            raise ScoreError(
                f"category {cat['id']} out of range "
                f"(pct {pct}, points {points}/{weight})")
        status = ("pass" if pct >= pass_min
                  else "warn" if pct >= warn_min else "fail")
        if cat.get("gate_critical") and pct < warn_min:
            caps.append(f"gate_critical_below_50pct:{cat['id']}")
        rows.append({"id": cat["id"], "weight": weight,
                     "pct": round(pct, 2), "points": round(points, 2),
                     "status": status,
                     "evidence": entry["evidence"]})
        total_points += points
        total_weight += weight
        if not cat.get("exclude_from_suite_quality"):
            suite_points += points
            suite_weight += weight
    if payload.get("open_p0"):
        caps.append("open_p0")
    if payload.get("ci_present") is False:
        caps.append("missing_ci")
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
        "tool": "score_rubric (NIN-891 A9, draft)",
        "rubric_version": rubric["rubric_version"],
        "rubric_status": rubric.get("status"),
        "calibration_status": rubric["calibration_status"],
        "score_is_gate_basis": False,
        "headline_rule": rubric.get("headline_rule"),
        "categories": rows,
        "overall_score_100": round(overall, 1),
        "suite_quality_score_100": (round(suite, 1)
                                    if suite is not None else None),
        "band": band,
        "gate_readiness": "not_ready" if caps else "no_cap_triggered",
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

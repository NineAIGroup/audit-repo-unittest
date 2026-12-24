#!/usr/bin/env python3
"""Versioned score rubric computation (A9 / NIN-891, DRAFT).

The agent supplies category evidence only (pct or points plus
evidence_refs per category, open-P0 flag); this CLI does all
arithmetic against a versioned rubric config, so a score can be
recomputed from packed inputs alone. The shipped rubric
(templates/score-rubric.v1-draft.json) is DRAFT-PENDING-APPROVAL and
uncalibrated: output always carries rubric version + calibration
status, and `calibrate` refuses to mark anything calibrated without
real (non-synthetic) calibration data and a named Human approver.

Subcommands:
  validate-rubric RUBRIC.json
  score --rubric RUBRIC.json --input EVIDENCE.json [--front-page]
      EVIDENCE: {"categories": [{"id", "pct"|"points",
      "evidence_refs": [...]}, ...], "open_p0": bool,
      "findings_summary": "..."}
  recompute-summary --rubric RUBRIC.json --summary audit-summary.json
      Recompute totals from a packed audit-summary's categories and
      compare with its declared verdict numbers.
  calibrate --rubric RUBRIC.json --points POINTS.json
      POINTS: [{"label": "weak|strong|atcp-poc|...", "synthetic":
      bool, "categories": [...]}, ...] — separation check only.

Stdlib only, no network.
"""
import argparse
import json
import sys
from pathlib import Path

DEFAULT_RUBRIC = (Path(__file__).resolve().parent.parent
                  / "templates/score-rubric.v1-draft.json")


def validate_rubric(rubric):
    problems = []
    for key in ("rubric_id", "rubric_version", "categories",
                "category_status_thresholds", "grade_bands_draft"):
        if key not in rubric:
            problems.append(f"rubric missing {key}")
    cats = rubric.get("categories") or []
    ids = [c.get("id") for c in cats]
    if len(ids) != len(set(ids)):
        problems.append("duplicate category ids")
    total = sum(c.get("weight", 0) for c in cats)
    if total != 100:
        problems.append(f"category weights sum to {total}, not 100")
    bands = rubric.get("grade_bands_draft") or []
    mins = [b.get("min_score") for b in bands]
    if mins != sorted(mins, reverse=True) or not mins \
            or mins[-1] != 0:
        problems.append(
            "grade bands must descend to a 0 floor")
    if rubric.get("calibration_status") == "calibrated" and not (
            rubric.get("approval") or {}).get("approved_by"):
        problems.append(
            "calibration_status=calibrated without a named approver")
    return problems


def _status(pct, thresholds):
    if pct >= thresholds["pass_min_pct"]:
        return "pass"
    if pct >= thresholds["warn_min_pct"]:
        return "warn"
    return "fail"


def compute_score(rubric, evidence):
    problems = validate_rubric(rubric)
    if problems:
        raise ValueError("; ".join(problems))
    supplied = {c["id"]: c for c in evidence.get("categories") or []}
    thresholds = rubric["category_status_thresholds"]
    rows, errors = [], []
    for cat in rubric["categories"]:
        cid, weight = cat["id"], cat["weight"]
        entry = supplied.get(cid)
        if entry is None:
            errors.append(f"missing category evidence: {cid}")
            continue
        if not entry.get("evidence_refs"):
            errors.append(
                f"category {cid} has no evidence_refs; agent must "
                "supply evidence, not bare numbers")
        pct, points = entry.get("pct"), entry.get("points")
        if pct is None and points is None:
            errors.append(f"category {cid}: supply pct or points")
            continue
        if pct is None:
            pct = round(100.0 * points / weight, 1)
        if points is None:
            points = round(weight * pct / 100.0, 2)
        if not (0 <= pct <= 100) or not (0 <= points <= weight):
            errors.append(
                f"category {cid}: pct/points out of range "
                f"(pct={pct}, points={points}, weight={weight})")
            continue
        if abs(points - weight * pct / 100.0) > 0.51:
            errors.append(
                f"category {cid}: points {points} inconsistent with "
                f"pct {pct} of weight {weight} (single-count ledger)")
            continue
        rows.append({"id": cid, "weight": weight, "pct": pct,
                     "points": points,
                     "status": _status(pct, thresholds),
                     "evidence_refs": entry["evidence_refs"]})
    extra = set(supplied) - {c["id"] for c in rubric["categories"]}
    if extra:
        errors.append(f"unknown categories supplied: {sorted(extra)}")
    if errors:
        raise ValueError("; ".join(errors))
    total = round(sum(r["points"] for r in rows), 2)
    excludes = set(rubric.get("suite_quality_excludes") or [])
    suite_rows = [r for r in rows if r["id"] not in excludes]
    suite_max = sum(r["weight"] for r in suite_rows)
    suite_pct = round(100.0 * sum(r["points"] for r in suite_rows)
                      / suite_max, 1) if suite_max else None
    grade = next(b["grade"] for b in rubric["grade_bands_draft"]
                 if total >= b["min_score"])
    caps = []
    if evidence.get("open_p0"):
        caps.append("open P0 finding caps gate at not_ready")
    doc = next((r for r in rows
                if r["id"] == "documentation_gate_honesty"), None)
    if doc and doc["status"] == "fail":
        caps.append(
            "documentation_gate_honesty fail caps gate at not_ready")
    return {
        "rubric_id": rubric["rubric_id"],
        "rubric_version": rubric["rubric_version"],
        "rubric_status": rubric.get("status"),
        "calibration_status": rubric.get("calibration_status"),
        "score_is_gate_basis": False,
        "categories": rows,
        "overall_score_100": total,
        "suite_quality_score_100": suite_pct,
        "grade_draft": grade,
        "gate_readiness": "not_ready" if caps else "ready_by_score_only",
        "cap_reasons": caps,
    }


def front_page(result, findings_summary=""):
    lines = [
        f"Grade (draft bands): {result['grade_draft']}",
        f"Findings: {findings_summary or '(see findings section)'}",
        f"Gate readiness: {result['gate_readiness']}"
        + (f" ({'; '.join(result['cap_reasons'])})"
           if result["cap_reasons"] else ""),
        "",
        f"Appendix index: score {result['overall_score_100']}/100, "
        f"suite quality {result['suite_quality_score_100']}/100 — "
        f"rubric {result['rubric_id']} v{result['rubric_version']} "
        f"({result['rubric_status']}), calibration: "
        f"{result['calibration_status']}; not a gate basis.",
    ]
    return "\n".join(lines) + "\n"


def recompute_summary(rubric, summary):
    evidence = {
        "categories": [
            {"id": c["id"], "points": c["points"], "pct": c["pct"],
             "evidence_refs": c.get("evidence_refs") or ["packed"]}
            for c in summary["categories"]],
        "open_p0": False,
    }
    result = compute_score(rubric, evidence)
    verdict = summary.get("verdict") or {}
    checks = {
        "overall_declared": verdict.get("overall_score_100"),
        "overall_recomputed": result["overall_score_100"],
        "suite_declared": verdict.get("suite_quality_score_100"),
        "suite_recomputed": result["suite_quality_score_100"],
    }
    checks["match"] = (
        checks["overall_declared"] == checks["overall_recomputed"]
        and abs((checks["suite_declared"] or 0)
                - (checks["suite_recomputed"] or 0)) < 0.05)
    result["recompute_checks"] = checks
    return result


def calibrate(rubric, points):
    scored = []
    for point in points:
        result = compute_score(rubric, point)
        scored.append({"label": point.get("label"),
                       "synthetic": bool(point.get("synthetic")),
                       "score": result["overall_score_100"],
                       "grade_draft": result["grade_draft"]})
    by_label = {s["label"]: s for s in scored}
    separation = None
    if "weak" in by_label and "strong" in by_label:
        gap = by_label["strong"]["score"] - by_label["weak"]["score"]
        separation = {
            "weak_score": by_label["weak"]["score"],
            "strong_score": by_label["strong"]["score"],
            "gap": round(gap, 2),
            "separates": gap > 0
            and by_label["weak"]["grade_draft"]
            != by_label["strong"]["grade_draft"],
        }
    any_synthetic = any(s["synthetic"] for s in scored)
    approved = (rubric.get("approval") or {}).get("approved_by")
    return {
        "rubric_version": rubric["rubric_version"],
        "points": scored, "separation": separation,
        "calibration_status": rubric.get("calibration_status"),
        "can_mark_calibrated": bool(
            separation and separation["separates"]
            and not any_synthetic and approved),
        "note": ("synthetic points prove arithmetic only; marking "
                 "calibrated needs real A1 weak/strong + atcp-poc "
                 "points and Human approval"
                 if any_synthetic or not approved else
                 "real points + approval present"),
    }


def _load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("validate-rubric",):
        p = sub.add_parser(name)
        p.add_argument("rubric", nargs="?", default=str(DEFAULT_RUBRIC))
    p = sub.add_parser("score")
    p.add_argument("--rubric", default=str(DEFAULT_RUBRIC))
    p.add_argument("--input", required=True)
    p.add_argument("--front-page", action="store_true")
    p = sub.add_parser("recompute-summary")
    p.add_argument("--rubric", default=str(DEFAULT_RUBRIC))
    p.add_argument("--summary", required=True)
    p = sub.add_parser("calibrate")
    p.add_argument("--rubric", default=str(DEFAULT_RUBRIC))
    p.add_argument("--points", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "validate-rubric":
            rubric = _load(args.rubric)
            problems = validate_rubric(rubric)
            print(json.dumps(
                {"rubric_version": rubric.get("rubric_version"),
                 "status": rubric.get("status"),
                 "calibration_status":
                     rubric.get("calibration_status"),
                 "problems": problems}, indent=2))
            return 0 if not problems else 1
        rubric = _load(args.rubric)
        if args.command == "score":
            evidence = _load(args.input)
            result = compute_score(rubric, evidence)
            if args.front_page:
                print(front_page(
                    result, evidence.get("findings_summary", "")),
                    end="")
            print(json.dumps(result, indent=2, sort_keys=True))
            return 0
        if args.command == "recompute-summary":
            result = recompute_summary(rubric, _load(args.summary))
            print(json.dumps(result["recompute_checks"], indent=2))
            return 0 if result["recompute_checks"]["match"] else 1
        result = calibrate(rubric, _load(args.points))
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    except (ValueError, OSError, json.JSONDecodeError,
            KeyError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

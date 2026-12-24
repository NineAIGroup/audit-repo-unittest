#!/usr/bin/env python3
"""A13 repeatability accounting (NIN-893).

Turns "every run finds new problems" into numbers:
- baseline repeat runs -> flakiness rate (a run whose headline
  outcome differs from the modal outcome, or an explicitly flaky
  test list),
- warnings trend + budget ratchet (budget may only go down;
  current warnings must fit the budget),
- fresh-clone setup check result, or not_checked with a reason,
- two audits of an unchanged repo: headline numbers identical, or
  every differing field carries a classification.

Fail-closed: not_checked without a reason, an unclassified headline
diff, a raised warnings budget, or missing run data are errors /
FAIL, never silently zero.

Input (JSON):
  {"repo_unchanged": true,
   "baseline_runs": [{"run": 1, "outcome": "pass", "warnings": 12,
                      "order": "normal"|"shuffled"|"parallel",
                      "flaky_tests": []}, ...],
   "warnings_budget": {"previous": 20, "current": 12},
   "fresh_clone_setup": {"status": "pass"|"fail"|"not_checked",
                         "reason": "...", "evidence": "..."},
   "headline_a": {...}, "headline_b": {...},
   "diff_classifications": {"field": "flaky|warnings|setup|"
                                     "environment|judgement"}}
Usage: repeatability.py --input runs.json [--out report.json]
Exit 0 pass, 1 fail, 2 invalid. Stdlib only.
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

DIFF_CLASSES = ("flaky", "warnings", "setup", "environment",
                "judgement")


class RepeatError(ValueError):
    pass


def assess(payload):
    if not isinstance(payload, dict):
        raise RepeatError("input must be a JSON object")
    runs = payload.get("baseline_runs")
    if not isinstance(runs, list) or len(runs) < 2:
        raise RepeatError(
            "baseline_runs needs at least 2 repeat runs; "
            "one run cannot measure repeatability")
    for r in runs:
        if not isinstance(r, dict) or not r.get("outcome"):
            raise RepeatError("every baseline run needs an outcome")
        if not isinstance(r.get("warnings"), (int, float)) \
                or isinstance(r.get("warnings"), bool):
            raise RepeatError(
                "every baseline run needs a warnings count "
                "(measured zero is 0, unknown is an error)")
    outcomes = Counter(r["outcome"] for r in runs)
    modal, modal_n = outcomes.most_common(1)[0]
    flaky_runs = [r for r in runs if r["outcome"] != modal
                  or r.get("flaky_tests")]
    flakiness_rate = len(flaky_runs) / len(runs)
    warnings_series = [r["warnings"] for r in runs]
    orders = sorted({r.get("order", "normal") for r in runs})

    budget = payload.get("warnings_budget") or {}
    prev, cur = budget.get("previous"), budget.get("current")
    if prev is None or cur is None:
        raise RepeatError(
            "warnings_budget needs previous and current "
            "(ratchet cannot be checked without both)")
    ratchet_ok = cur <= prev
    within_budget = max(warnings_series) <= cur

    setup = payload.get("fresh_clone_setup") or {}
    status = setup.get("status")
    if status not in ("pass", "fail", "not_checked"):
        raise RepeatError(
            "fresh_clone_setup.status must be pass/fail/not_checked")
    if status == "not_checked" and not setup.get("reason"):
        raise RepeatError(
            "fresh_clone_setup not_checked needs a reason")
    if status in ("pass", "fail") and not setup.get("evidence"):
        raise RepeatError(
            "fresh_clone_setup pass/fail needs evidence")

    head_a, head_b = payload.get("headline_a"), payload.get(
        "headline_b")
    if not isinstance(head_a, dict) or not isinstance(head_b, dict):
        raise RepeatError("headline_a and headline_b are required")
    classifications = payload.get("diff_classifications") or {}
    diff_fields = sorted(
        k for k in set(head_a) | set(head_b)
        if head_a.get(k) != head_b.get(k))
    unclassified = [k for k in diff_fields
                    if classifications.get(k) not in DIFF_CLASSES]
    headline_ok = not unclassified
    if payload.get("repo_unchanged") and diff_fields \
            and not classifications:
        headline_ok = False

    checks = {
        "warnings_ratchet_not_raised": ratchet_ok,
        "warnings_within_budget": within_budget,
        "fresh_clone_setup_not_failed": status != "fail",
        "headline_identical_or_classified": headline_ok,
    }
    return {
        "tool": "repeatability (NIN-893 A13)",
        "baseline_runs": len(runs),
        "orders_used": orders,
        "modal_outcome": modal,
        "flaky_runs": len(flaky_runs),
        "flakiness_rate": round(flakiness_rate, 4),
        "warnings_series": warnings_series,
        "warnings_trend": ("down" if warnings_series[-1]
                           < warnings_series[0] else
                           "up" if warnings_series[-1]
                           > warnings_series[0] else "flat"),
        "warnings_budget": {"previous": prev, "current": cur},
        "fresh_clone_setup": setup,
        "headline_diff_fields": diff_fields,
        "diff_classifications": {k: classifications.get(k)
                                 for k in diff_fields},
        "unclassified_diff_fields": unclassified,
        "checks": checks,
        "result": "PASS" if all(checks.values()) else "FAIL",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    try:
        payload = json.loads(Path(args.input).read_text("utf-8"))
        report = assess(payload)
    except (RepeatError, OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    text = json.dumps(report, indent=2, ensure_ascii=False)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0 if report["result"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())

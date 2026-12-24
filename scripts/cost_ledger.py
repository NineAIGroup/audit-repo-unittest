#!/usr/bin/env python3
"""A14 cost/time accounting (NIN-893).

Records per-stage wall time, agent/model identity, and token or
execution cost when available, so an audit's cost is known before
promising the next one and A1/A2/A3 runs can be compared on cost.
The report line puts cost next to the rating.

Honesty rules: unavailable cost is `not_checked` with the total
marked partial — never zero, never estimated. A stage with no
timing is an error, not a silent 0. Currency is required whenever
a money amount is present.

Input (JSON):
  {"rating": "Useful with important gaps",
   "agent": {"operator_id": "...", "model": "..."},
   "stages": [{"stage": "plan", "wall_seconds": 120,
               "tokens": 5000, "cost": 0.42, "currency": "USD"},
              {"stage": "core", "wall_seconds": 480}]}
Usage: cost_ledger.py --input cost.json [--out report.json]
Exit 0 ok, 2 invalid. Stdlib only.
"""
import argparse
import json
import sys
from pathlib import Path


class CostError(ValueError):
    pass


def _num(value, label):
    if not isinstance(value, (int, float)) \
            or isinstance(value, bool) or value < 0:
        raise CostError(f"{label} must be a non-negative number")
    return float(value)


def assess(payload):
    if not isinstance(payload, dict):
        raise CostError("input must be a JSON object")
    agent = payload.get("agent") or {}
    if not agent.get("operator_id") or not agent.get("model"):
        raise CostError(
            "agent.operator_id and agent.model are required "
            "(use 'unknown' explicitly, never omit)")
    stages = payload.get("stages")
    if not isinstance(stages, list) or not stages:
        raise CostError("stages must be a non-empty list")
    rows, seen = [], set()
    total_wall = total_tokens = total_cost = 0.0
    tokens_known = cost_known = True
    currencies = set()
    for s in stages:
        if not isinstance(s, dict) or not s.get("stage"):
            raise CostError("every stage needs a name")
        if s["stage"] in seen:
            raise CostError(f"duplicate stage {s['stage']}")
        seen.add(s["stage"])
        if "wall_seconds" not in s:
            raise CostError(
                f"stage {s['stage']} has no wall_seconds; "
                "untimed is an error, not zero")
        wall = _num(s["wall_seconds"], s["stage"])
        row = {"stage": s["stage"], "wall_seconds": wall}
        total_wall += wall
        if "tokens" in s and s["tokens"] is not None:
            row["tokens"] = _num(s["tokens"], s["stage"])
            total_tokens += row["tokens"]
        else:
            row["tokens"] = None
            tokens_known = False
        if "cost" in s and s["cost"] is not None:
            if not s.get("currency"):
                raise CostError(
                    f"stage {s['stage']} cost needs a currency")
            row["cost"] = _num(s["cost"], s["stage"])
            row["currency"] = s["currency"]
            currencies.add(s["currency"])
            total_cost += row["cost"]
        else:
            row["cost"] = None
            cost_known = False
        rows.append(row)
    if len(currencies) > 1:
        raise CostError(
            f"mixed currencies {sorted(currencies)}; convert "
            "before recording, never sum across currencies")
    currency = next(iter(currencies), None)
    rating = payload.get("rating") or "not_recorded"
    cost_text = (f"{total_cost:.2f} {currency}" if cost_known
                 else "cost not_checked (partial data)")
    return {
        "tool": "cost_ledger (NIN-893 A14)",
        "rating": rating,
        "agent": {"operator_id": agent["operator_id"],
                  "model": agent["model"]},
        "stages": rows,
        "total_wall_seconds": total_wall,
        "total_tokens": total_tokens if tokens_known else None,
        "tokens_status": "measured" if tokens_known
                         else "not_checked",
        "total_cost": round(total_cost, 4) if cost_known else None,
        "currency": currency,
        "cost_status": "measured" if cost_known else "not_checked",
        "report_line": (
            f"Rating: {rating} · wall time {total_wall:.0f}s · "
            f"{cost_text} · agent {agent['operator_id']} / "
            f"{agent['model']}"),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    try:
        payload = json.loads(Path(args.input).read_text("utf-8"))
        report = assess(payload)
    except (CostError, OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    text = json.dumps(report, indent=2, ensure_ascii=False)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())

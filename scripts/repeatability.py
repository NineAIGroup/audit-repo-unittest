#!/usr/bin/env python3
"""Repeatability + cost accounting (A13+A14 / NIN-893).

A13: run a baseline command N times (optionally shuffled test order
is the caller's command concern; `--shuffle-seed` is recorded and
exported as AUDIT_SHUFFLE_SEED for commands that honour it), parse
headline counts + warnings with caller-supplied regexes (never
invent counts: unparsed = null + confidence low), flakiness rate,
warnings trend + budget ratchet (budget may only fall), fresh-clone
install check, and a classified diff of two runs' headline numbers.

A14: stage cost ledger — wall time per stage, agent/model identity,
token/execution cost when available (absent = not_checked, never
estimated), rendered as a markdown table for the report front page.

Subcommands:
  repeat   --runs N --cmd CMD [--count-regex NAME=REGEX ...]
           [--warnings-regex REGEX] [--shuffle-seed S] [--out JSON]
  compare  RUN_A.json RUN_B.json     classified headline diff
  ratchet  --budget N --warnings N [--previous-budget N]
  fresh-clone --repo PATH_OR_URL --cmd CMD [--setup-cmd CMD]
  cost-record --ledger JSON --stage NAME --seconds S
           [--agent ID] [--model ID] [--tokens N] [--cost-usd X]
  cost-report --ledger JSON          markdown table + totals
  timed    --ledger JSON --stage NAME [--agent ID] [--model ID]
           -- CMD...                 run CMD, record its wall time

Stdlib only. Commands run via shell (caller-supplied audit commands);
this tool records exit code, duration and parsed counts only.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = "repeatability/1.0"
COST_SCHEMA = "cost-ledger/1.0"


def _now():
    return datetime.now(timezone.utc).isoformat()


def _parse_counts(text, count_regexes, warnings_regex):
    counts, confidence = {}, "high"
    for name, pattern in (count_regexes or {}).items():
        match = re.search(pattern, text)
        if match:
            counts[name] = int(match.group(1))
        else:
            counts[name] = None
            confidence = "low"
    warnings = None
    if warnings_regex:
        match = re.search(warnings_regex, text)
        warnings = int(match.group(1)) if match else None
        if warnings is None:
            confidence = "low"
    return counts, warnings, confidence


def run_once(cmd, count_regexes=None, warnings_regex=None, env=None,
             cwd=None, timeout=600):
    started = time.monotonic()
    proc = subprocess.run(cmd, shell=True, capture_output=True,
                          text=True, cwd=cwd, timeout=timeout,
                          env=env)
    duration = round(time.monotonic() - started, 3)
    output = (proc.stdout or "") + (proc.stderr or "")
    counts, warnings, confidence = _parse_counts(
        output, count_regexes, warnings_regex)
    return {"exit_code": proc.returncode, "duration_s": duration,
            "counts": counts, "warnings": warnings,
            "parse_confidence": confidence,
            "output_tail": output[-2000:]}


def repeat(cmd, runs, count_regexes=None, warnings_regex=None,
           shuffle_seed=None, cwd=None):
    if runs < 1:
        raise ValueError("runs must be >= 1")
    env = dict(os.environ)
    if shuffle_seed is not None:
        env["AUDIT_SHUFFLE_SEED"] = str(shuffle_seed)
    results = [run_once(cmd, count_regexes, warnings_regex, env=env,
                        cwd=cwd) for _ in range(runs)]
    exit_codes = [r["exit_code"] for r in results]
    passes = sum(1 for c in exit_codes if c == 0)
    flaky = 0 < passes < runs
    warnings_series = [r["warnings"] for r in results]
    headline = results[0]["counts"] if results else {}
    return {
        "schema": SCHEMA, "kind": "repeat", "at": _now(),
        "command": cmd, "runs": runs, "shuffle_seed": shuffle_seed,
        "results": results,
        "flakiness": {
            "passes": passes, "fails": runs - passes,
            "flaky": flaky,
            "flakiness_rate": (min(passes, runs - passes) / runs
                               if runs else None),
        },
        "warnings_trend": warnings_series,
        "headline_counts": headline,
        "identical_headlines": all(
            r["counts"] == headline for r in results),
    }


def compare_runs(a, b):
    """Classified diff of two repeat/headline records."""
    def headline(rec):
        return rec.get("headline_counts") or rec.get("counts") or {}
    ha, hb = headline(a), headline(b)
    diffs = []
    for key in sorted(set(ha) | set(hb)):
        va, vb = ha.get(key), hb.get(key)
        if va == vb:
            cls = "identical"
        elif va is None or vb is None:
            cls = "unparsed_in_one_run"
        else:
            cls = "count_changed"
        diffs.append({"metric": key, "a": va, "b": vb, "class": cls})
    wa = (a.get("warnings_trend") or [a.get("warnings")])[0]
    wb = (b.get("warnings_trend") or [b.get("warnings")])[0]
    if wa != wb:
        diffs.append({"metric": "warnings", "a": wa, "b": wb,
                      "class": ("unparsed_in_one_run"
                                if wa is None or wb is None
                                else "warnings_changed")})
    changed = [d for d in diffs if d["class"] != "identical"]
    return {"schema": SCHEMA, "kind": "compare", "at": _now(),
            "identical": not changed, "diffs": diffs,
            "changed": changed}


def check_ratchet(budget, warnings, previous_budget=None):
    problems = []
    if previous_budget is not None and budget > previous_budget:
        problems.append(
            f"warnings budget rose {previous_budget} -> {budget}; "
            "ratchet only falls")
    if warnings is None:
        return {"ok": False, "status": "not_checked",
                "problems": problems + [
                    "warnings count unparsed; budget not_checked"]}
    if warnings > budget:
        problems.append(f"warnings {warnings} exceed budget {budget}")
    return {"ok": not problems,
            "status": "PASS" if not problems else "FAIL",
            "budget": budget, "warnings": warnings,
            "problems": problems}


def fresh_clone(repo, cmd, setup_cmd=None):
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "clone"
        clone = subprocess.run(
            ["git", "clone", "--quiet", str(repo), str(dest)],
            capture_output=True, text=True, timeout=300)
        if clone.returncode != 0:
            return {"schema": SCHEMA, "kind": "fresh-clone",
                    "status": "FAIL", "stage": "clone",
                    "detail": clone.stderr[-500:]}
        head = subprocess.run(
            ["git", "-C", str(dest), "rev-parse", "HEAD"],
            capture_output=True, text=True)
        record = {"schema": SCHEMA, "kind": "fresh-clone",
                  "repo": str(repo),
                  "head": head.stdout.strip() or None, "at": _now()}
        if setup_cmd:
            setup = run_once(setup_cmd, cwd=str(dest))
            record["setup"] = setup
            if setup["exit_code"] != 0:
                record.update(status="FAIL", stage="setup")
                return record
        else:
            record["setup"] = "not_checked (no setup command given)"
        check = run_once(cmd, cwd=str(dest))
        record["check"] = check
        record["status"] = "PASS" if check["exit_code"] == 0 else "FAIL"
        record["stage"] = "check"
        return record


def load_ledger(path):
    path = Path(path)
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"schema": COST_SCHEMA, "stages": []}


def cost_record(ledger_path, stage, seconds, agent=None, model=None,
                tokens=None, cost_usd=None):
    ledger = load_ledger(ledger_path)
    entry = {"stage": stage, "wall_seconds": round(float(seconds), 3),
             "agent": agent or "not_checked",
             "model": model or "not_checked",
             "tokens": tokens if tokens is not None else "not_checked",
             "cost_usd": (cost_usd if cost_usd is not None
                          else "not_checked"),
             "at": _now()}
    ledger["stages"].append(entry)
    Path(ledger_path).write_text(
        json.dumps(ledger, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    return entry


def cost_report(ledger):
    stages = ledger.get("stages", [])
    lines = ["| Stage | Wall time (s) | Agent | Model | Tokens | "
             "Cost (USD) |", "|---|---:|---|---|---:|---:|"]
    total_s, total_cost, cost_known = 0.0, 0.0, bool(stages)
    for s in stages:
        lines.append(
            f"| {s['stage']} | {s['wall_seconds']} | {s['agent']} | "
            f"{s['model']} | {s['tokens']} | {s['cost_usd']} |")
        total_s += float(s["wall_seconds"])
        if isinstance(s["cost_usd"], (int, float)):
            total_cost += float(s["cost_usd"])
        else:
            cost_known = False
    total_cost_s = (f"{round(total_cost, 4)}" if cost_known
                    else "not_checked (some stages unpriced)")
    lines.append(f"| **Total** | **{round(total_s, 3)}** | | | | "
                 f"**{total_cost_s}** |")
    return "\n".join(lines) + "\n"


def _emit(record, out=None):
    text = json.dumps(record, indent=2, sort_keys=True)
    if out:
        Path(out).write_text(text + "\n", encoding="utf-8")
    print(text)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("repeat")
    p.add_argument("--runs", type=int, default=2)
    p.add_argument("--cmd", required=True)
    p.add_argument("--count-regex", action="append", default=[],
                   help="NAME=REGEX with one capture group (repeat)")
    p.add_argument("--warnings-regex", default=None)
    p.add_argument("--shuffle-seed", default=None)
    p.add_argument("--out", default=None)

    p = sub.add_parser("compare")
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("--out", default=None)

    p = sub.add_parser("ratchet")
    p.add_argument("--budget", type=int, required=True)
    p.add_argument("--warnings", type=int, default=None)
    p.add_argument("--previous-budget", type=int, default=None)

    p = sub.add_parser("fresh-clone")
    p.add_argument("--repo", required=True)
    p.add_argument("--cmd", required=True)
    p.add_argument("--setup-cmd", default=None)
    p.add_argument("--out", default=None)

    p = sub.add_parser("cost-record")
    p.add_argument("--ledger", required=True)
    p.add_argument("--stage", required=True)
    p.add_argument("--seconds", type=float, required=True)
    p.add_argument("--agent", default=None)
    p.add_argument("--model", default=None)
    p.add_argument("--tokens", type=int, default=None)
    p.add_argument("--cost-usd", type=float, default=None)

    p = sub.add_parser("cost-report")
    p.add_argument("--ledger", required=True)

    p = sub.add_parser("timed")
    p.add_argument("--ledger", required=True)
    p.add_argument("--stage", required=True)
    p.add_argument("--agent", default=None)
    p.add_argument("--model", default=None)
    p.add_argument("cmd", nargs=argparse.REMAINDER)

    args = parser.parse_args(argv)
    if args.command == "repeat":
        regexes = {}
        for item in args.count_regex:
            name, _, pattern = item.partition("=")
            regexes[name] = pattern
        record = repeat(args.cmd, args.runs, regexes,
                        args.warnings_regex, args.shuffle_seed)
        _emit(record, args.out)
        return 0 if not record["flakiness"]["flaky"] else 1
    if args.command == "compare":
        a = json.loads(Path(args.a).read_text(encoding="utf-8"))
        b = json.loads(Path(args.b).read_text(encoding="utf-8"))
        record = compare_runs(a, b)
        _emit(record, args.out)
        return 0 if record["identical"] else 1
    if args.command == "ratchet":
        record = check_ratchet(args.budget, args.warnings,
                               args.previous_budget)
        _emit(record)
        return 0 if record["ok"] else 1
    if args.command == "fresh-clone":
        record = fresh_clone(args.repo, args.cmd, args.setup_cmd)
        _emit(record, args.out)
        return 0 if record["status"] == "PASS" else 1
    if args.command == "cost-record":
        _emit(cost_record(args.ledger, args.stage, args.seconds,
                          args.agent, args.model, args.tokens,
                          args.cost_usd))
        return 0
    if args.command == "cost-report":
        print(cost_report(load_ledger(args.ledger)), end="")
        return 0
    if args.command == "timed":
        cmd = args.cmd[1:] if args.cmd[:1] == ["--"] else args.cmd
        if not cmd:
            parser.error("timed needs a command after --")
        started = time.monotonic()
        proc = subprocess.run(cmd)
        seconds = time.monotonic() - started
        _emit(cost_record(args.ledger, args.stage, seconds,
                          args.agent, args.model))
        return proc.returncode
    return 2


if __name__ == "__main__":
    sys.exit(main())

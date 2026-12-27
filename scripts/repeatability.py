#!/usr/bin/env python3
"""Repeatability + cost accounting (A13+A14 / NIN-893, NIN-901).

A13: run a baseline command N times (optionally shuffled test order
is the caller's command concern; `--shuffle-seed` is recorded and
exported as AUDIT_SHUFFLE_SEED for commands that honour it), parse
headline counts + warnings with caller-supplied regexes (never
invent counts: unparsed = null + confidence low), flakiness rate,
warnings trend + budget ratchet (budget may only fall), fresh-clone
install check, and a classified diff of two runs' headline numbers.

Pre-registered threshold (NIN-901, fixed before running, not tuned
after seeing results): at least 3 runs of the full suite, headline
counts identical across every run, and zero deviating runs. Reports
state the observed count ("0/3 observed"); absence of observed
flakes in N runs is never worded as proof of stability. Per-test
outcomes (caller-supplied `--per-test-regex` with test-id and
outcome capture groups) yield a per-test flake list, and every
record carries an environment fingerprint.

A14: stage cost ledger — stage is a fixed enum (unknown stages are
rejected), each entry records the source of its figures and splits
wall time into work vs waiting; agent/model identity and
token/execution cost when available (absent = not_checked, never
estimated), rendered as a markdown table for the report front page.
No cost-per-finding metric is computed or rendered: findings are
not a denominator this ledger vouches for.

Subcommands:
  repeat   --runs N --cmd CMD [--count-regex NAME=REGEX ...]
           [--warnings-regex REGEX] [--per-test-regex REGEX]
           [--shuffle-seed S] [--out JSON]
  compare  RUN_A.json RUN_B.json     classified headline diff
  ratchet  --budget N --warnings N [--previous-budget N]
  fresh-clone --repo PATH_OR_URL --cmd CMD [--setup-cmd CMD]
  cost-record --ledger JSON --stage STAGE [--seconds S]
           [--work-seconds S] [--wait-seconds S] [--source SRC]
           [--agent ID] [--model ID] [--tokens N] [--cost-usd X]
  cost-report --ledger JSON          markdown table + totals
  timed    --ledger JSON --stage STAGE [--agent ID] [--model ID]
           -- CMD...                 run CMD, record its wall time

Stdlib only. Commands run via shell (caller-supplied audit commands);
this tool records exit code, duration and parsed counts only.
"""
import argparse
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = "repeatability/1.1"
COST_SCHEMA = "cost-ledger/1.1"

# Pre-registered reproducibility threshold (NIN-901). Changing these
# after seeing results invalidates the claim; change them in a
# reviewed commit before the runs, or not at all.
MIN_RUNS = 3
THRESHOLD = {
    "min_runs": MIN_RUNS,
    "headline_counts_identical": True,
    "max_deviating_runs": 0,
    "suite_scope": "full suite, not a subset",
    "wording": "report '<deviating>/<runs> observed'; never claim "
               "stability beyond the runs actually observed",
}

# Fixed cost-stage enum (NIN-901). Free-text stages made ledgers
# incomparable across runs; unknown stages are rejected, not filed.
COST_STAGES = ("setup", "plan", "core", "verify", "report")


def _now():
    return datetime.now(timezone.utc).isoformat()


def environment_fingerprint(cwd=None):
    """Identity of the machine/runtime a record was produced on.

    Deliberately excludes hostname, username and environment values:
    the fingerprint exists so two records can be told apart (or
    matched), not to leak who ran them. Repo HEAD is read when cwd
    is inside a git work tree, else not_checked.
    """
    head = None
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True,
            text=True, cwd=cwd, timeout=10)
        if proc.returncode == 0:
            head = proc.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        head = None
    return {
        "python_version": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "platform": platform.platform(),
        "system": platform.system(),
        "machine": platform.machine(),
        "repo_head": head or "not_checked",
        "schema": SCHEMA,
    }


def _parse_per_test(text, per_test_regex):
    """{test_id: outcome} from a 2-group regex; last match wins."""
    outcomes = {}
    if not per_test_regex:
        return outcomes
    for match in re.finditer(per_test_regex, text, re.MULTILINE):
        outcomes[match.group(1)] = match.group(2)
    return outcomes


def per_test_flakes(results):
    """Tests whose outcome was not the same in every run.

    A test missing from a run counts as outcome "missing" for that
    run, so a test that silently stops running is listed too.
    """
    test_ids = set()
    for result in results:
        test_ids.update(result.get("per_test") or {})
    flakes = []
    for test_id in sorted(test_ids):
        outcomes = [(r.get("per_test") or {}).get(test_id, "missing")
                    for r in results]
        if len(set(outcomes)) > 1:
            flakes.append({"test": test_id, "outcomes": outcomes})
    return flakes


def evaluate_threshold(results, min_runs=MIN_RUNS):
    """Check run results against the pre-registered threshold.

    A run deviates when its (exit_code, headline counts) signature
    differs from the modal signature. The verdict wording is the
    observed count only, e.g. "0/3 observed" — it never upgrades
    few clean runs into a stability claim.
    """
    runs = len(results)
    signatures = [
        (r.get("exit_code"),
         json.dumps(r.get("counts") or {}, sort_keys=True))
        for r in results]
    modal = Counter(signatures).most_common(1)[0][0] if runs else None
    deviating = sum(1 for sig in signatures if sig != modal)
    headline = results[0].get("counts") if results else {}
    identical = all(r.get("counts") == headline for r in results)
    flakes = per_test_flakes(results)
    problems = []
    if runs < min_runs:
        problems.append(
            f"only {runs} run(s); threshold pre-registers "
            f">= {min_runs} runs of the full suite")
    if not identical:
        problems.append("headline counts differ across runs")
    if deviating:
        problems.append(
            f"{deviating}/{runs} observed deviating run(s)")
    if flakes:
        problems.append(
            f"{len(flakes)} per-test flake(s) observed")
    return {
        "status": "PASS" if not problems else "FAIL",
        "runs": runs,
        "required_runs": min_runs,
        "identical_headlines": identical,
        "deviating_runs": deviating,
        "observed": f"{deviating}/{runs} observed",
        "per_test_flakes": flakes,
        "problems": problems,
    }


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
             cwd=None, timeout=600, per_test_regex=None):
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
            "per_test": _parse_per_test(output, per_test_regex),
            "output_tail": output[-2000:]}


def repeat(cmd, runs, count_regexes=None, warnings_regex=None,
           shuffle_seed=None, cwd=None, per_test_regex=None):
    if runs < 1:
        raise ValueError("runs must be >= 1")
    env = dict(os.environ)
    if shuffle_seed is not None:
        env["AUDIT_SHUFFLE_SEED"] = str(shuffle_seed)
    results = [run_once(cmd, count_regexes, warnings_regex, env=env,
                        cwd=cwd, per_test_regex=per_test_regex)
               for _ in range(runs)]
    exit_codes = [r["exit_code"] for r in results]
    passes = sum(1 for c in exit_codes if c == 0)
    flaky = 0 < passes < runs
    warnings_series = [r["warnings"] for r in results]
    headline = results[0]["counts"] if results else {}
    threshold_check = evaluate_threshold(results)
    return {
        "schema": SCHEMA, "kind": "repeat", "at": _now(),
        "command": cmd, "runs": runs, "shuffle_seed": shuffle_seed,
        "environment": environment_fingerprint(cwd=cwd),
        "threshold": dict(THRESHOLD),
        "threshold_check": threshold_check,
        "results": results,
        "flakiness": {
            "passes": passes, "fails": runs - passes,
            "flaky": flaky,
            "flakiness_rate": (min(passes, runs - passes) / runs
                               if runs else None),
            # Observed count only; never a stability claim.
            "observed": threshold_check["observed"],
            "per_test_flakes": threshold_check["per_test_flakes"],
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
                  "environment": environment_fingerprint(cwd=str(dest)),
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


def cost_record(ledger_path, stage, seconds=None, agent=None,
                model=None, tokens=None, cost_usd=None, source=None,
                work_seconds=None, wait_seconds=None):
    """Append one stage entry; stage must be in COST_STAGES.

    Wall time splits into work vs waiting: give both parts (wall is
    their sum), or give `seconds` alone and the split stays
    not_checked. Giving all three with a mismatched sum is rejected
    rather than silently reconciled. `source` names where the
    figures came from (e.g. "timed-command", "provider-billing",
    "manual"); absent source is not_checked, never assumed. No
    cost-per-finding figure is derived here or in the report.
    """
    if stage not in COST_STAGES:
        raise ValueError(
            f"unknown cost stage {stage!r}; fixed enum is "
            f"{', '.join(COST_STAGES)}")
    if source is not None and not str(source).strip():
        raise ValueError("source must be non-empty when given")
    if work_seconds is not None or wait_seconds is not None:
        work = float(work_seconds or 0.0)
        wait = float(wait_seconds or 0.0)
        if work < 0 or wait < 0:
            raise ValueError("work/wait seconds must be >= 0")
        wall = work + wait
        if seconds is not None and abs(float(seconds) - wall) > 0.001:
            raise ValueError(
                f"seconds {seconds} != work {work} + wait {wait}")
    elif seconds is not None:
        wall, work, wait = float(seconds), None, None
    else:
        raise ValueError(
            "give seconds, or work_seconds/wait_seconds")
    ledger = load_ledger(ledger_path)
    ledger["schema"] = COST_SCHEMA
    entry = {"stage": stage, "wall_seconds": round(wall, 3),
             "work_seconds": (round(work, 3) if work is not None
                              else "not_checked"),
             "wait_seconds": (round(wait, 3) if wait is not None
                              else "not_checked"),
             "source": source or "not_checked",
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
    lines = ["| Stage | Wall (s) | Work (s) | Wait (s) | Source | "
             "Agent | Model | Tokens | Cost (USD) |",
             "|---|---:|---:|---:|---|---|---|---:|---:|"]
    total_s, total_work, total_wait = 0.0, 0.0, 0.0
    split_known = bool(stages)
    total_cost, cost_known = 0.0, bool(stages)
    for s in stages:
        lines.append(
            f"| {s['stage']} | {s['wall_seconds']} | "
            f"{s.get('work_seconds', 'not_checked')} | "
            f"{s.get('wait_seconds', 'not_checked')} | "
            f"{s.get('source', 'not_checked')} | {s['agent']} | "
            f"{s['model']} | {s['tokens']} | {s['cost_usd']} |")
        total_s += float(s["wall_seconds"])
        if isinstance(s.get("work_seconds"), (int, float)):
            total_work += float(s["work_seconds"])
            total_wait += float(s["wait_seconds"])
        else:
            split_known = False
        if isinstance(s["cost_usd"], (int, float)):
            total_cost += float(s["cost_usd"])
        else:
            cost_known = False
    total_cost_s = (f"{round(total_cost, 4)}" if cost_known
                    else "not_checked (some stages unpriced)")
    work_s = round(total_work, 3) if split_known else "not_checked"
    wait_s = round(total_wait, 3) if split_known else "not_checked"
    lines.append(f"| **Total** | **{round(total_s, 3)}** | "
                 f"**{work_s}** | **{wait_s}** | | | | | "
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
    p.add_argument("--runs", type=int, default=MIN_RUNS,
                   help="pre-registered threshold needs >= "
                        f"{MIN_RUNS} runs of the full suite")
    p.add_argument("--cmd", required=True)
    p.add_argument("--count-regex", action="append", default=[],
                   help="NAME=REGEX with one capture group (repeat)")
    p.add_argument("--warnings-regex", default=None)
    p.add_argument("--per-test-regex", default=None,
                   help="REGEX with (test_id, outcome) capture "
                        "groups, e.g. unittest -v lines")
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
    p.add_argument("--stage", required=True, choices=COST_STAGES)
    p.add_argument("--seconds", type=float, default=None)
    p.add_argument("--work-seconds", type=float, default=None)
    p.add_argument("--wait-seconds", type=float, default=None)
    p.add_argument("--source", default=None,
                   help="where the figures came from, e.g. "
                        "provider-billing / manual")
    p.add_argument("--agent", default=None)
    p.add_argument("--model", default=None)
    p.add_argument("--tokens", type=int, default=None)
    p.add_argument("--cost-usd", type=float, default=None)

    p = sub.add_parser("cost-report")
    p.add_argument("--ledger", required=True)

    p = sub.add_parser("timed")
    p.add_argument("--ledger", required=True)
    p.add_argument("--stage", required=True, choices=COST_STAGES)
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
                        args.warnings_regex, args.shuffle_seed,
                        per_test_regex=args.per_test_regex)
        _emit(record, args.out)
        return 0 if record["threshold_check"]["status"] == "PASS" \
            else 1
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
        try:
            entry = cost_record(
                args.ledger, args.stage, args.seconds,
                args.agent, args.model, args.tokens, args.cost_usd,
                source=args.source,
                work_seconds=args.work_seconds,
                wait_seconds=args.wait_seconds)
        except ValueError as exc:
            parser.error(str(exc))
        _emit(entry)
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
        # A timed command is all work, no waiting, by construction;
        # queue/approval waiting is recorded via cost-record.
        _emit(cost_record(args.ledger, args.stage, seconds,
                          args.agent, args.model,
                          source="timed-command",
                          work_seconds=seconds, wait_seconds=0.0))
        return proc.returncode
    return 2


if __name__ == "__main__":
    sys.exit(main())

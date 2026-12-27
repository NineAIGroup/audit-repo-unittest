#!/usr/bin/env python3
"""A3a proof runner (NIN-886): audit a non-Python suite, config only.

Copies sample/ into a temp sandbox, runs baseline x3, coverage, and
scripts/mutation_runner.py with audit-config.json (only sandbox/log_dir
filled in), builds evidence/report.json from the measured numbers,
validates it with scripts/report_pack.py, and runs a negative check
(tampered report must fail validation). Toolkit code is not modified.

Usage: python3 evals/nonpython-node/run_proof.py [--out DIR]
Exit 0 only if baseline, mutation run, validate, negative check and
recomputation all agree.
"""
import argparse
import csv
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
BASE_COMMIT = "cf6b850215b2f470944bddfbb9cdaa15cc76c515"  # main at branch point


def run(argv, cwd):
    proc = subprocess.run(argv, cwd=cwd, capture_output=True, text=True,
                          timeout=300)
    return proc.returncode, proc.stdout + proc.stderr


def parse_node_counts(log):
    counts = {}
    for key in ("tests", "pass", "fail", "skipped"):
        m = re.search(rf"^\S* {key} (\d+)$", log, re.M)
        counts[key] = int(m.group(1)) if m else None
    return counts


def parse_coverage(log):
    # "ℹ src/cart.js |  96.00 | ..." style rows from node coverage.
    rows = []
    for line in log.splitlines():
        m = re.search(r"([\w./-]+\.js)\s*\|\s*([\d.]+)\s*\|", line)
        if m and "all files" not in line:
            rows.append((m.group(1), float(m.group(2))))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(HERE / "evidence"))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    cfg = json.loads((HERE / "audit-config.json").read_text())

    with tempfile.TemporaryDirectory(prefix="a3a-") as td:
        sandbox = Path(td) / "sandbox"
        shutil.copytree(HERE / "sample", sandbox)
        log_dir = Path(td) / "mutation-logs"

        baselines = []
        for i in range(3):
            code, log = run(cfg["command"], sandbox)
            counts = parse_node_counts(log)
            print(f"baseline {i + 1}: exit={code} counts={counts}")
            if code != 0 or counts["fail"] != 0:
                print(log)
                return 1
            baselines.append(counts)
        if len({json.dumps(b, sort_keys=True) for b in baselines}) != 1:
            print("baseline counts differ across runs (flaky)")
            return 1
        (out / "baseline.log").write_text(log)

        code, cov_log = run(cfg["coverage_command"], sandbox)
        cov_rows = parse_coverage(cov_log)
        print(f"coverage: exit={code} rows={cov_rows}")
        (out / "coverage.log").write_text(cov_log)

        mut_cfg = dict(cfg)
        mut_cfg.pop("_comment", None)
        mut_cfg.pop("framework", None)
        mut_cfg.pop("coverage_command", None)
        mut_cfg["sandbox"] = str(sandbox)
        mut_cfg["log_dir"] = str(log_dir)
        mut_cfg_path = Path(td) / "mutation-config.json"
        mut_cfg_path.write_text(json.dumps(mut_cfg, indent=2))
        code, mut_log = run(
            [sys.executable, str(REPO / "scripts" / "mutation_runner.py"),
             str(mut_cfg_path)], REPO)
        print(f"mutation_runner: exit={code}")
        print(mut_log)
        if code != 0:
            return 1
        summary = (log_dir / "summary.tsv").read_text()
        (out / "mutation-summary.tsv").write_text(summary)

    rows = list(csv.DictReader(summary.splitlines(), delimiter="\t"))
    rows = [r for r in rows if r["id"] != "baseline"]
    killed = sum(r["result"] == "KILLED" for r in rows)
    survived = sum(r["result"] == "SURVIVED" for r in rows)
    infra = sum(r["result"] == "INFRA-ERROR" for r in rows)
    timeout = sum(r["result"] == "TIMEOUT" for r in rows)
    b = baselines[0]
    findings = []
    for i, r in enumerate([r for r in rows if r["result"] == "SURVIVED"], 1):
        findings.append({
            "id": f"F{i}",
            "title": f"Survived mutation {r['id']}: {r['mutation']}",
            "area": "nonpython-node sample",
            "behaviour": r["behaviour"],
            "source_type": "mutation",
            "risk": "behaviour can break without any test failing",
            "priority": "P1",
            "fixture_needed": "none; add an exact assertion for this behaviour",
            "evidence": "evidence/mutation-summary.tsv",
            "effect_if_broken": "silent regression in the sample behaviour",
            "prototype_test": None,
            "status_headline": "open",
            "status_app_only": "open",
        })
    label = ("Strong" if survived == 0 else
             "Useful with important gaps" if killed >= survived else "Weak")
    report = {
        "schema_version": "1.0",
        "generated_at": datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"),
        "repo": {"name": "audit-repo-unittest evals/nonpython-node/sample",
                 "commit": BASE_COMMIT},
        "audit_sequence": 1,
        "snapshot_kind": "ORIGINAL",
        "audit": {
            "method": "config-only audit: node:test suite via "
                      "scripts/mutation_runner.py + report_pack.py",
            "mutation_set_id": "M1-M6 in audit-config.json",
            "thresholds_summary": "Strong requires 0 survived sampled "
                                  "mutations; recorded before the run in "
                                  "run_proof.py label rule.",
            "toolkit_name": "audit-repo-unittest toolkit",
        },
        "verdict": {
            "label": label, "label_app_only": label,
            "label_app_only_basis": "sample is app-only; no CI scripts "
                                    "in scope",
            "score_indicative": {
                "overall_10": None, "overall_is_official": False,
                "overall_basis": "no numeric score assigned; label only",
                "app_only_10": None, "app_only_is_official": False,
                "app_only_basis": "no numeric score assigned",
            },
            "verdict_scale_enum": ["No tests", "Decorative", "Weak",
                                   "Useful with important gaps", "Strong"],
        },
        "metrics": {
            "tests_total_defined": b["tests"],
            "tests_executed": b["pass"] + b["fail"],
            "tests_passed": b["pass"], "tests_failed": b["fail"],
            "tests_skipped": b["skipped"],
            "pass_rate_pct": round(b["pass"] / (b["pass"] + b["fail"]) * 100, 1),
            "pass_rate_of_defined_pct": round(b["pass"] / b["tests"] * 100, 1),
            "assertions": None,
            "assertions_source": "not counted for node:test (not_checked)",
            "baseline_runs": 3, "flaky_runs_observed": 0,
            "duration_seconds_median": None,
            "duration_source": "not recorded (not_checked)",
        },
        "coverage": {
            "tool": "node --experimental-test-coverage (line %)",
            "statements_total": None, "statements_missed": None,
            "coverage_pct": cov_rows[0][1] if cov_rows else None,
            "modules": [{"path": p, "statements": None, "missed": None,
                         "pct": pct, "missed_lines": []}
                        for p, pct in cov_rows],
        },
        "test_quality": {
            "strengths": ["exact assert.equal on amounts and rates"],
            "weaknesses": ["B2 case-insensitivity untested (see findings)"],
        },
        "mutations": {
            "total_sampled": len(rows), "killed": killed,
            "survived": survived, "infra_error": infra, "timeout": timeout,
            "kill_rate_pct": round(killed / (killed + survived) * 100, 1)
            if killed + survived else 0.0,
            "kill_rate_of_sampled_pct": round(killed / len(rows) * 100, 1),
            "kill_rate_formula": "killed / (killed + survived)",
            "results": [{
                "id": r["id"], "behaviour": r["behaviour"],
                "break_applied": r["mutation"],
                "result": r["result"].replace("-", "_"),
                "exit_code": int(r["exit"]) if r["exit"] else None,
                "failing_count": None,
                "failing_tests": [r["failing_tests"]] if r["failing_tests"]
                else [],
                "caught_by": [],
                "prototype_status": "NOT_APPLICABLE_KILLED"
                if r["result"] == "KILLED" else "ABSENT",
            } for r in rows],
        },
        "findings": findings,
        "owner_decisions": [],
        "suggestions": [{
            "priority": "P1",
            "title": "Add exact assertion for each survived mutation",
            "finding_ids": [f["id"] for f in findings],
            "owner_decision_ids": [], "test_names": [],
            "prototype_status": "NONE",
        }] if findings else [],
        "inventory_summary": {
            "counting_method": "B1-B6 behaviours listed in src/cart.js header",
            "behaviours_total": 6, "behaviours_with_no_test": 0,
            "areas": [], "prose_discrepancy_note": "none",
        },
        "history": [], "pstack_skills": [],
        "openspec": {"cli_version": None, "pinned_commit": None,
                     "install_route": "not used", "used_in": "not used",
                     "changes": []},
        "agent_communication": {"marker_format": "none", "marker_aliases": {},
                                "applied_to": "none", "rule": "none"},
        "checkpoints": [],
        "same_vendor_reviewer_caveat": "Proof run by the implementing "
                                       "agent; independent review is the "
                                       "PR review, not claimed here.",
        "limits": [
            "Framework is node:test, not Go test or Jest (see README).",
            "Coverage is Node experimental line %; statement counts "
            "not_checked (null).",
            "Mutation sample is 6 hand-picked breaks, not exhaustive.",
            "checkpoints empty: legacy result-only report, no formal "
            "gate claim.",
        ],
        "evidence_index": [
            {"base": "evals/nonpython-node", "path": "evidence/baseline.log",
             "kind": "log"},
            {"base": "evals/nonpython-node", "path": "evidence/coverage.log",
             "kind": "log"},
            {"base": "evals/nonpython-node",
             "path": "evidence/mutation-summary.tsv", "kind": "log"},
        ],
    }
    report_path = out / "report.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n")

    code, log = run([sys.executable, str(REPO / "scripts" / "report_pack.py"),
                     "validate", str(report_path)], REPO)
    print(f"report_pack validate: exit={code}\n{log}")
    if code != 0:
        return 1

    # Negative check: tamper a number, validation must fail.
    tampered = json.loads(report_path.read_text())
    tampered["mutations"]["killed"] += 1
    with tempfile.TemporaryDirectory() as td:
        bad = Path(td) / "report.json"
        bad.write_text(json.dumps(tampered))
        code, log = run([sys.executable,
                         str(REPO / "scripts" / "report_pack.py"),
                         "validate", str(bad)], REPO)
    print(f"negative (tampered killed+1) validate: exit={code}")
    if code == 0:
        print("FAIL: tampered report validated")
        return 1

    # Recompute from packaged evidence, independent of the report build.
    rows2 = list(csv.DictReader(
        (out / "mutation-summary.tsv").read_text().splitlines(),
        delimiter="\t"))
    k2 = sum(r["result"] == "KILLED" for r in rows2)
    s2 = sum(r["result"] == "SURVIVED" for r in rows2)
    assert (k2, s2) == (killed, survived), "recompute mismatch"
    digest = hashlib.sha256(report_path.read_bytes()).hexdigest()
    print(f"recompute ok: killed={k2} survived={s2} "
          f"tests_passed={b['pass']} coverage_pct={report['coverage']['coverage_pct']}")
    print(f"report.json sha256={digest}")
    print("PROOF OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())

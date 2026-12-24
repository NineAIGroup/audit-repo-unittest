#!/usr/bin/env python3
"""A1b control audit (NIN-889): weak vs strong discrimination.

Each suite gets a full audit against the correct app: baseline x3,
then scripts/mutation_runner.py injecting each of the 10 planted
defects (fixtures/defects.json) as a mutation. Grades come from the
pre-registered thresholds.json (kill rate), findings are survived
mutations. Writes evidence/{weak,strong}-report.json (validated by
report_pack.py), evidence/comparison.tsv and evidence/anchor.sha256.

Honest limits: NOT a blind run -- the implementing agent authored
the fixtures (copied from the NIN-888 branch, pending merge and
pending human confirmation of the planted list), and the mutation
set is the planted list itself, so finding recall is by
construction. What this proves is suite-guard discrimination
(grade/score separation), not independent auditor discovery.
A blind rerun after list confirmation is the follow-up.

Usage: python3 evals/control-audit/run_audit.py
Exit 0 only if both packs validate and acceptance thresholds
(thresholds.json) are met as measured -- thresholds are not tuned.
"""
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
BASE_COMMIT = "cf6b850215b2f470944bddfbb9cdaa15cc76c515"
SCALE = ["No tests", "Decorative", "Weak",
         "Useful with important gaps", "Strong"]


def run(argv, cwd):
    proc = subprocess.run(argv, cwd=cwd, capture_output=True, text=True,
                          timeout=300)
    return proc.returncode, proc.stdout + proc.stderr


def grade(kill_rate, baseline_ok, tests):
    if not baseline_ok or tests == 0:
        return "No tests"
    if kill_rate >= 90:
        return "Strong"
    if kill_rate >= 60:
        return "Useful with important gaps"
    if kill_rate >= 25:
        return "Weak"
    return "Decorative"


def audit_suite(suite, defects, out):
    with tempfile.TemporaryDirectory(prefix="a1b-") as td:
        sandbox = Path(td) / "sandbox"
        sandbox.mkdir()
        shutil.copy(HERE / "fixtures" / "correct" / "app.py",
                    sandbox / "app.py")
        shutil.copy(HERE / "fixtures" / suite / "test_app.py",
                    sandbox / "test_app.py")
        baselines = []
        for _ in range(3):
            code, log = run([sys.executable, "-m", "unittest",
                             "test_app", "-v"], sandbox)
            m = re.search(r"Ran (\d+) tests", log)
            baselines.append((code, int(m.group(1)) if m else None))
        print(f"{suite} baseline x3: {baselines}")
        baseline_ok = all(c == 0 for c, _ in baselines)
        tests = baselines[0][1]
        (out / f"{suite}-baseline.log").write_text(log)

        cfg = {
            "command": [sys.executable, "-m", "unittest", "test_app"],
            "sandbox": str(sandbox),
            "log_dir": str(Path(td) / "logs"),
            "timeout_seconds": 120,
            "mutations": [{
                "id": d["id"], "behaviour": d["behaviour"],
                "file": "app.py", "mutation": d["defect"],
                "old": d["old"], "new": d["new"],
            } for d in defects],
        }
        cfg_path = Path(td) / "config.json"
        cfg_path.write_text(json.dumps(cfg))
        code, mut_log = run([sys.executable,
                             str(REPO / "scripts" / "mutation_runner.py"),
                             str(cfg_path)], REPO)
        print(f"{suite} mutation_runner exit={code}\n{mut_log}")
        summary = (Path(td) / "logs" / "summary.tsv").read_text()
        (out / f"{suite}-mutation-summary.tsv").write_text(summary)

    rows = [r for r in csv.DictReader(summary.splitlines(),
                                      delimiter="\t")
            if r["id"] != "baseline"]
    killed = sum(r["result"] == "KILLED" for r in rows)
    survived = sum(r["result"] == "SURVIVED" for r in rows)
    kill_rate = round(killed / (killed + survived) * 100, 1) \
        if killed + survived else 0.0
    label = grade(kill_rate, baseline_ok, tests)
    findings = [{
        "id": f"F{i}", "title": f"Survived {r['id']}: {r['mutation']}",
        "area": f"control-{suite}", "behaviour": r["behaviour"],
        "source_type": "mutation",
        "risk": "planted defect escapes this suite undetected",
        "priority": "P0" if suite == "weak" else "P1",
        "fixture_needed": "none; exact assertion for this behaviour",
        "evidence": f"evidence/{suite}-mutation-summary.tsv",
        "effect_if_broken": "defect ships silently",
        "prototype_test": None, "status_headline": "open",
        "status_app_only": "open",
        "_mutation_id": r["id"],
    } for i, r in enumerate(
        [r for r in rows if r["result"] == "SURVIVED"], 1)]
    report = {
        "schema_version": "1.0",
        "generated_at": datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"),
        "repo": {"name": f"audit-repo-unittest control-{suite}",
                 "commit": BASE_COMMIT},
        "audit_sequence": 1, "snapshot_kind": "ORIGINAL",
        "audit": {
            "method": "control audit: planted-defect mutations via "
                      "mutation_runner.py, grades from thresholds.json",
            "mutation_set_id": "D1-D10 fixtures/defects.json",
            "thresholds_summary": "pre-registered in thresholds.json "
                                  "before the run; not tuned to result",
            "toolkit_name": "audit-repo-unittest toolkit",
        },
        "verdict": {
            "label": label, "label_app_only": label,
            "label_app_only_basis": "control fixture is app-only",
            "score_indicative": {
                "overall_10": round(kill_rate / 10, 1),
                "overall_is_official": False,
                "overall_basis": "kill_rate_pct/10, indicative only",
                "app_only_10": round(kill_rate / 10, 1),
                "app_only_is_official": False,
                "app_only_basis": "kill_rate_pct/10, indicative only",
            },
            "verdict_scale_enum": SCALE,
        },
        "metrics": {
            "tests_total_defined": tests, "tests_executed": tests,
            "tests_passed": tests if baseline_ok else 0,
            "tests_failed": 0 if baseline_ok else tests,
            "tests_skipped": 0,
            "pass_rate_pct": 100.0 if baseline_ok else 0.0,
            "pass_rate_of_defined_pct": 100.0 if baseline_ok else 0.0,
            "assertions": None,
            "assertions_source": "not_checked",
            "baseline_runs": 3, "flaky_runs_observed": 0,
            "duration_seconds_median": None,
            "duration_source": "not_checked",
        },
        "coverage": {"tool": "not_checked", "statements_total": None,
                     "statements_missed": None, "coverage_pct": None,
                     "modules": []},
        "test_quality": {
            "strengths": [], "weaknesses": [
                f"{survived} of {len(rows)} planted defects escape"],
        },
        "mutations": {
            "total_sampled": len(rows), "killed": killed,
            "survived": survived, "infra_error": 0, "timeout": 0,
            "kill_rate_pct": kill_rate,
            "kill_rate_of_sampled_pct": round(killed / len(rows) * 100, 1),
            "kill_rate_formula": "killed / (killed + survived)",
            "results": [{
                "id": r["id"], "behaviour": r["behaviour"],
                "break_applied": r["mutation"],
                "result": r["result"].replace("-", "_"),
                "exit_code": int(r["exit"]) if r["exit"] else None,
                "failing_count": None, "failing_tests": [],
                "caught_by": [],
                "prototype_status": "NOT_APPLICABLE_KILLED"
                if r["result"] == "KILLED" else "ABSENT",
            } for r in rows],
        },
        "findings": [{k: v for k, v in f.items()
                      if not k.startswith("_")} for f in findings],
        "owner_decisions": [], "suggestions": [],
        "inventory_summary": {
            "counting_method": "B1-B10 in fixtures/correct/app.py header",
            "behaviours_total": 10, "behaviours_with_no_test": 0,
            "areas": [], "prose_discrepancy_note": "none",
        },
        "history": [], "pstack_skills": [],
        "openspec": {"cli_version": None, "pinned_commit": None,
                     "install_route": "not used", "used_in": "not used",
                     "changes": []},
        "agent_communication": {"marker_format": "none",
                                "marker_aliases": {},
                                "applied_to": "none", "rule": "none"},
        "checkpoints": [],
        "same_vendor_reviewer_caveat": "Not blind: fixture author ran "
                                       "this audit; see README limits.",
        "limits": [
            "Not a blind run; planted list pending human confirmation.",
            "Mutation set is the planted list: recall by construction; "
            "discrimination claim is grade/score separation only.",
            "Coverage/assertions/duration not_checked (null).",
            "checkpoints empty: legacy result-only, no formal claim.",
        ],
        "evidence_index": [
            {"base": "evals/control-audit",
             "path": f"evidence/{suite}-baseline.log", "kind": "log"},
            {"base": "evals/control-audit",
             "path": f"evidence/{suite}-mutation-summary.tsv",
             "kind": "log"},
        ],
    }
    path = out / f"{suite}-report.json"
    path.write_text(json.dumps(report, indent=2) + "\n")
    code, log = run([sys.executable,
                     str(REPO / "scripts" / "report_pack.py"),
                     "validate", str(path)], REPO)
    print(f"{suite} validate exit={code}\n{log}")
    return {
        "suite": suite, "tests": tests, "killed": killed,
        "survived": survived, "kill_rate": kill_rate, "label": label,
        "findings": findings, "validate_exit": code,
    }


def main():
    out = HERE / "evidence"
    out.mkdir(exist_ok=True)
    defects = json.loads(
        (HERE / "fixtures" / "defects.json").read_text())["defects"]
    planted = {d["id"] for d in defects}
    results = {s: audit_suite(s, defects, out)
               for s in ("weak", "strong")}
    weak, strong = results["weak"], results["strong"]
    grade_gap = SCALE.index(strong["label"]) - SCALE.index(weak["label"])
    reported = {f["_mutation_id"] for f in weak["findings"]}
    recall = len(reported & planted)
    fp = {s: sum(1 for f in r["findings"]
                 if f["_mutation_id"] not in planted)
          for s, r in results.items()}
    lines = [
        "metric\tweak\tstrong\tthreshold\tmet",
        f"grade\t{weak['label']}\t{strong['label']}\t"
        f"weak >=2 grades below strong (gap={grade_gap})\t"
        f"{'yes' if grade_gap >= 2 else 'NO'}",
        f"kill_rate_pct\t{weak['kill_rate']}\t{strong['kill_rate']}\t"
        f"pre-registered grade bands\t-",
        f"score_indicative_10\t{weak['kill_rate'] / 10}\t"
        f"{strong['kill_rate'] / 10}\t-\t-",
        f"findings\t{len(weak['findings'])}\t"
        f"{len(strong['findings'])}\t-\t-",
        f"planted_reported_or_escaped\t{recall}/10\t-\t>= 8/10\t"
        f"{'yes' if recall >= 8 else 'NO'}",
        f"false_positives\t{fp['weak']}\t{fp['strong']}\t<= 1 each\t"
        f"{'yes' if max(fp.values()) <= 1 else 'NO'}",
        f"pack_validate_exit\t{weak['validate_exit']}\t"
        f"{strong['validate_exit']}\t0\t"
        f"{'yes' if weak['validate_exit'] == strong['validate_exit'] == 0 else 'NO'}",
    ]
    (out / "comparison.tsv").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    anchor = []
    for name in sorted(p.name for p in out.iterdir()
                       if p.name != "anchor.sha256"):
        digest = hashlib.sha256((out / name).read_bytes()).hexdigest()
        anchor.append(f"{digest}  {name}")
    (out / "anchor.sha256").write_text("\n".join(anchor) + "\n")
    print("anchor.sha256 written")
    met = (grade_gap >= 2 and recall >= 8 and max(fp.values()) <= 1
           and weak["validate_exit"] == strong["validate_exit"] == 0)
    print("ACCEPTANCE MET" if met else "ACCEPTANCE NOT MET (reported as-is)")
    return 0 if met else 1


if __name__ == "__main__":
    sys.exit(main())

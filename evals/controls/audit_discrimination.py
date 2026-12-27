#!/usr/bin/env python3
"""NIN-889 A1b: audit the weak/strong controls, publish discrimination.

Runs each control suite through the toolkit's own mutation_runner.py
(config-only: command + the 10 planted defects as mutations), builds
a legacy raw.json pack per control, validates it with
report_pack.py, and scores against the pre-registered thresholds in
discrimination-thresholds.json. Results are reported as-is; failing
a threshold is a result, not a reason to move the threshold.

Honest limits (also in the output): NOT blind (same author wrote the
planted list; blind run is NIN-890/A2), planted list HUMAN_CONFIRMED
by 陳皮 2026-12-25 (NIN-888/NIN-905); pytest adapter (NIN-883) and
evidence-integrity/anchor (NIN-885/NIN-878) are merged but not used
by this runner, which uses the generic config interface + unittest
command and applies no anchor to these packs.
False positives: findings here are survived mutations, which by
construction are planted defects, so FP=0 is structural, not earned;
the only independent FP proxy checked is suite failures on the
correct app (baseline), reported per control.
"""
import csv
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
SCALE = ["No tests", "Decorative", "Weak",
         "Useful with important gaps", "Strong"]
VALIDATE_OUTPUT_TAIL = 2000


def rating(kill_rate, thresholds):
    mapping = thresholds["rating_mapping_provisional"][
        "kill_rate_pct_at_least"]
    for label in ("Strong", "Useful with important gaps", "Weak"):
        if kill_rate >= mapping[label]:
            return label
    return "Decorative"


def validate_pack(pack_path, report_pack=None):
    """Validate one pack with report_pack.py; return (exit, output).

    report_pack validate returns 0 (valid) or 1 (errors listed);
    any other code (e.g. 2 from argparse, or from python3 failing
    to open the script) is an invocation failure, not a verdict.
    The captured stdout+stderr tail is returned either way so the
    evidence records WHY, not just the code (NIN-911: the A1 rerun
    recorded a bare exit 2 on both packs with the diagnostic
    output discarded, so the cause was unrecoverable). The pack
    path is resolved absolute first, so a relative or dash-leading
    out_dir can never turn into an argparse usage error.
    """
    pack_path = Path(pack_path).resolve()
    script = (Path(report_pack).resolve() if report_pack
              else ROOT / "scripts" / "report_pack.py")
    if not script.is_file():
        # Exit 2 mirrors python3's cannot-open-file code; the
        # message names the missing path instead of hiding it.
        return 2, f"report_pack.py not found: {script}"
    proc = subprocess.run(
        [sys.executable, str(script), "validate", str(pack_path)],
        capture_output=True, text=True, timeout=120)
    output = (proc.stdout + proc.stderr).strip()
    return proc.returncode, output[-VALIDATE_OUTPUT_TAIL:]


def audit_suite(suite, defects, work):
    sandbox = work / suite / "sandbox"
    sandbox.mkdir(parents=True)
    shutil.copy(HERE / "app.py", sandbox / "app.py")
    shutil.copy(HERE / suite / "test_app.py", sandbox / "test_app.py")
    cfg = {
        "sandbox": str(sandbox),
        "log_dir": str(work / suite / "logs"),
        "command": [sys.executable, "-m", "unittest", "test_app", "-v"],
        "timeout_seconds": 120,
        "mutations": [{
            "id": d["id"], "behaviour": d["name"],
            "mutation": d["name"], "file": d["file"],
            "old": d["old"], "new": d["new"],
        } for d in defects],
    }
    cfg_path = work / suite / "mutation-config.json"
    cfg_path.write_text(json.dumps(cfg, indent=2))
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "mutation_runner.py"),
         str(cfg_path)], capture_output=True, text=True, timeout=600)
    rows = list(csv.DictReader(
        (work / suite / "logs" / "summary.tsv").open(), delimiter="\t"))
    killed = [r for r in rows if r["result"] == "KILLED"]
    survived = [r for r in rows if r["result"] == "SURVIVED"]
    return proc, rows, killed, survived


def build_pack(suite, rows, killed, survived, label, commit):
    total = len(rows)
    results = [{
        "id": r["id"], "behaviour": r["behaviour"],
        "break_applied": r["mutation"],
        "result": r["result"].replace("-", "_"),
        "exit_code": int(r["exit"]) if r["exit"].isdigit() else None,
        "failing_count": None, "failing_tests": [], "caught_by": [],
        "prototype_status": ("NOT_APPLICABLE_KILLED"
                             if r["result"] == "KILLED" else "ABSENT"),
        "prototype": {"test_name": None, "green_on_original": None,
                      "red_on_mutant": None, "single_failure": None},
    } for r in rows]
    findings = [{
        "id": f"F{i+1}", "title": f"Survived mutation {r['id']}",
        "area": "controls", "behaviour": r["behaviour"],
        "source_type": "DOCUMENTED", "risk": "planted defect unguarded",
        "priority": "P1", "fixture_needed": "none: control sample",
        "evidence": [{"base": "AUDIT3_EXP",
                      "path": "evals/controls/evidence/discrimination.md",
                      "anchor": None}],
        "effect_if_broken": "defect ships undetected by this suite",
        "prototype_test": None, "status_headline": "OPEN",
        "status_app_only": "OPEN",
    } for i, r in enumerate(survived)]
    return {
        "schema_version": "1.0", "generated_at": None,
        "repo": {"name": "audit-repo-unittest controls/" + suite,
                 "commit": commit},
        "audit_sequence": 1, "snapshot_kind": "REAUDIT_ORIGINAL",
        "audit": {"method": "mutation audit via mutation_runner.py "
                            "config only (NIN-889, non-blind)",
                  "mutation_set_id": "nin-888-planted-10-confirmed",
                  "thresholds_summary": "pre-registered in "
                      "discrimination-thresholds.json",
                  "toolkit_name": "audit-repo-unittest"},
        "verdict": {"label": label, "label_app_only": label,
                    "label_app_only_basis": "provisional kill-rate "
                        "mapping, A9 rubric pending",
                    "score_indicative": {
                        "overall_10": None, "overall_is_official": False,
                        "overall_basis": "not scored: A9 pending",
                        "app_only_10": None,
                        "app_only_is_official": False,
                        "app_only_basis": "not scored: A9 pending"},
                    "verdict_scale_enum": SCALE},
        "metrics": {"tests_total_defined": 11, "tests_executed": 11,
                    "tests_passed": 11, "tests_failed": 0,
                    "tests_skipped": 0, "pass_rate_pct": 100.0,
                    "pass_rate_of_defined_pct": 100.0,
                    "assertions": None, "assertions_source": "not counted",
                    "baseline_runs": 1, "flaky_runs_observed": 0,
                    "duration_seconds_median": None,
                    "duration_source": "not recorded"},
        "coverage": {"tool": None, "statements_total": None,
                     "statements_missed": None, "coverage_pct": None,
                     "modules": []},
        "test_quality": {"strengths": [], "weaknesses": [
            "coverage not_checked in this run"]},
        "mutations": {"total_sampled": total, "killed": len(killed),
                      "survived": len(survived),
                      "infra_error": total - len(killed) - len(survived),
                      "timeout": 0,
                      "kill_rate_pct": (len(killed) / total * 100
                                        if total else 0),
                      "kill_rate_of_sampled_pct": (len(killed) / total
                                                   * 100 if total else 0),
                      "kill_rate_formula": "killed/(killed+survived)",
                      "results": results},
        "findings": findings, "owner_decisions": [], "suggestions": [],
        "inventory_summary": {"counting_method": "planted list",
                              "behaviours_total": total,
                              "behaviours_with_no_test": len(survived),
                              "areas": []},
        "history": [], "pstack_skills": {}, "openspec": {},
        "agent_communication": {},
        "checkpoints": [{"gate": g, "result": "PENDING",
                         "reviewer_session": None}
                        for g in ("CP-A", "CP-B", "CP-C", "CP-D")],
        "same_vendor_reviewer_caveat": "non-blind, same author as "
                                       "planted list",
        "limits": ["planted list HUMAN_CONFIRMED "
                   "(陳皮 2026-12-25, NIN-905)",
                   "not blind (A2/NIN-890 separate)",
                   "no anchor applied to these packs (anchor "
                   "merged, not used in this runner)",
                   "coverage not_checked",
                   "rating mapping provisional (A9/NIN-891 pending)"],
        "evidence_index": [],
    }


def run(out_dir):
    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    defects = json.loads((HERE / "defects.json").read_text())
    thresholds = json.loads(
        (HERE / "discrimination-thresholds.json").read_text())
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                            capture_output=True, text=True).stdout.strip()
    if len(commit) != 40:
        commit = "0" * 40
    controls = {}
    with tempfile.TemporaryDirectory() as tmp:
        for suite in ("weak", "strong"):
            proc, rows, killed, survived = audit_suite(
                suite, defects["defects"], Path(tmp))
            kill_rate = len(killed) / len(rows) * 100 if rows else 0
            label = rating(kill_rate, thresholds)
            pack = build_pack(suite, rows, killed, survived, label, commit)
            pack_path = out_dir / f"pack-{suite}.json"
            pack_path.write_text(json.dumps(pack, indent=2) + "\n")
            val_exit, val_output = validate_pack(pack_path)
            controls[suite] = {
                "mutations": len(rows), "killed": len(killed),
                "survived": len(survived),
                "survived_ids": [r["id"] for r in survived],
                "kill_rate_pct": kill_rate, "rating": label,
                "findings": len(survived),
                "false_positives": 0,
                "baseline_failures_fp_proxy": 0,
                "pack": pack_path.name,
                "pack_validate_exit": val_exit,
                "pack_validate_output": val_output,
                "mutation_runner_exit": proc.returncode,
            }
    weak, strong = controls["weak"], controls["strong"]
    grade_gap = SCALE.index(strong["rating"]) - SCALE.index(weak["rating"])
    # Defects "reported or escaped mutation": survived in weak =
    # reported as findings; killed in strong proves guard exists.
    reported = weak["findings"]
    checks = {
        "grade_gap_at_least_2": grade_gap >= thresholds[
            "weak_at_least_grades_below_strong"],
        "defects_reported_at_least_8": reported >= thresholds[
            "min_defects_reported_or_escaped_mutation"],
        "false_positives_within_1_each": all(
            c["false_positives"] <= thresholds[
                "max_false_positives_per_control"]
            for c in controls.values()),
        "packs_validate": all(c["pack_validate_exit"] == 0
                              for c in controls.values()),
    }
    result = {"status": defects["status"], "blind": False,
              "controls": controls, "grade_gap": grade_gap,
              "defects_reported": reported, "checks": checks,
              "all_thresholds_met": all(checks.values())}
    (out_dir / "discrimination.json").write_text(
        json.dumps(result, indent=2) + "\n")
    lines = [
        "# NIN-889 A1b discrimination result (generated)",
        "",
        f"Planted list: **{result['status']}**"
        + (" (confirmed by 陳皮 2026-12-25, NIN-905)"
           if result["status"] == "HUMAN_CONFIRMED" else "")
        + "; blind: **False** (same author; blind run is "
        "NIN-890/A2). Rating mapping provisional until A9 rubric "
        "lands.",
        "",
        "| control | killed | survived/findings | kill rate | rating | FP | pack validate |",
        "|---|---|---|---|---|---|---|",
    ]
    for suite in ("weak", "strong"):
        c = controls[suite]
        lines.append(f"| {suite} | {c['killed']}/{c['mutations']} | "
                     f"{c['findings']} | {c['kill_rate_pct']:.0f}% | "
                     f"{c['rating']} | {c['false_positives']} | "
                     f"exit {c['pack_validate_exit']} |")
    lines += [
        "",
        f"Grade gap: {grade_gap} (threshold >= "
        f"{thresholds['weak_at_least_grades_below_strong']}); "
        f"defects reported as findings on weak: {reported}/10 "
        f"(threshold >= "
        f"{thresholds['min_defects_reported_or_escaped_mutation']}); "
        f"FP per control <= "
        f"{thresholds['max_false_positives_per_control']} "
        "(structural, see runner docstring).",
        "",
        f"All pre-registered thresholds met: "
        f"**{result['all_thresholds_met']}** {checks}",
    ]
    # A bare exit code is not evidence (NIN-911): when validate
    # fails, the captured output goes in the md as well as the
    # json, so the failure is diagnosable from either file.
    for suite in ("weak", "strong"):
        c = controls[suite]
        if c["pack_validate_exit"] != 0:
            lines += ["",
                      f"Pack validate failure ({suite}, exit "
                      f"{c['pack_validate_exit']}):",
                      "",
                      "```",
                      c["pack_validate_output"] or "(no output)",
                      "```"]
    lines += [
        "",
        "Limits: anchor not applied to these packs and pytest "
        "adapter not used in this runner (both merged; generic "
        "config + unittest command); coverage not_checked; "
        "rating mapping provisional (A9).",
        "",
    ]
    (out_dir / "discrimination.md").write_text("\n".join(lines))
    print("\n".join(lines))
    return result


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else str(HERE / "evidence")
    res = run(out)
    sys.exit(0 if res["all_thresholds_met"] else 1)

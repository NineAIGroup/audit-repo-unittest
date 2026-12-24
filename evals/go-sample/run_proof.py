#!/usr/bin/env python3
"""NIN-886 A3a proof: audit a Go test suite changing config only.

Reads audit.config.json (command + mutations + inventory), copies the
sample to a disposable sandbox, runs baseline, then the toolkit's
mutation_runner.py with a config generated from audit.config.json,
builds a legacy raw.json pack, validates it with report_pack.py,
and recomputes every reported number from the captured logs.
No toolkit code (scripts/, templates/) is modified; the git diff of
this PR is the proof. Go binary: $GO_BIN or `go` on PATH.
"""
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
SCALE = ["No tests", "Decorative", "Weak",
         "Useful with important gaps", "Strong"]


def go_bin():
    return os.environ.get("GO_BIN") or shutil.which("go")


def run(out_dir):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cfg = json.loads((HERE / "audit.config.json").read_text())
    go = go_bin()
    if not go:
        raise SystemExit("go binary not found (set GO_BIN or PATH)")
    command = [go if c == "go" else c for c in cfg["command"]]
    env = dict(os.environ)
    env.setdefault("GOPATH", tempfile.mkdtemp(prefix="go-sample-gopath-"))
    env.setdefault("GOCACHE", tempfile.mkdtemp(prefix="go-sample-gocache-"))
    with tempfile.TemporaryDirectory() as tmp:
        sandbox = Path(tmp) / "sandbox"
        sandbox.mkdir()
        for name in ("go.mod", "calc.go", "calc_test.go"):
            shutil.copy(HERE / name, sandbox / name)
        base = subprocess.run(command, cwd=sandbox, capture_output=True,
                              text=True, env=env, timeout=300)
        baseline_log = base.stdout + base.stderr
        (out_dir / "baseline.log").write_text(baseline_log)
        passed = len(re.findall(r"^--- PASS:", baseline_log, re.M))
        failed = len(re.findall(r"^--- FAIL:", baseline_log, re.M))
        cov = re.search(r"coverage: ([\d.]+)% of statements", baseline_log)
        coverage_pct = float(cov.group(1)) if cov else None
        mut_cfg = {
            "sandbox": str(sandbox), "log_dir": str(Path(tmp) / "logs"),
            "command": command, "timeout_seconds": 300,
            "env": {"GOPATH": env["GOPATH"], "GOCACHE": env["GOCACHE"]},
            "mutations": [{**m, "mutation": m["behaviour"]}
                          for m in cfg["mutations"]],
        }
        cfg_path = Path(tmp) / "mutation-config.json"
        cfg_path.write_text(json.dumps(mut_cfg, indent=2))
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "mutation_runner.py"),
             str(cfg_path)], capture_output=True, text=True, timeout=900)
        (out_dir / "mutation-runner.log").write_text(
            proc.stdout + proc.stderr)
        rows = list(csv.DictReader(
            (Path(tmp) / "logs" / "summary.tsv").open(), delimiter="\t"))
        # Scrub the local go binary path from evidence (repo-safe).
        (out_dir / "mutations.tsv").write_text(
            (Path(tmp) / "logs" / "summary.tsv").read_text()
            .replace(str(go), "go"))
    killed = [r for r in rows if r["result"] == "KILLED"]
    survived = [r for r in rows if r["result"] == "SURVIVED"]
    total = len(rows)
    kill_rate = len(killed) / total * 100 if total else 0
    label = ("Strong" if kill_rate >= 90 else
             "Useful with important gaps" if kill_rate >= 70 else
             "Weak" if kill_rate >= 40 else "Decorative")
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                            capture_output=True, text=True).stdout.strip()
    if len(commit) != 40:
        commit = "0" * 40
    pack = {
        "schema_version": "1.0", "generated_at": None,
        "repo": {"name": "audit-repo-unittest evals/go-sample",
                 "commit": commit},
        "audit_sequence": 1, "snapshot_kind": "REAUDIT_ORIGINAL",
        "audit": {"method": "Go test suite audited config-only via "
                            "mutation_runner.py (NIN-886)",
                  "mutation_set_id": "nin-886-go-5",
                  "thresholds_summary": "provisional kill-rate mapping",
                  "toolkit_name": "audit-repo-unittest"},
        "verdict": {"label": label, "label_app_only": label,
                    "label_app_only_basis": "provisional, A9 pending",
                    "score_indicative": {
                        "overall_10": None, "overall_is_official": False,
                        "overall_basis": "not scored: A9 pending",
                        "app_only_10": None,
                        "app_only_is_official": False,
                        "app_only_basis": "not scored: A9 pending"},
                    "verdict_scale_enum": SCALE},
        "metrics": {"tests_total_defined": passed + failed,
                    "tests_executed": passed + failed,
                    "tests_passed": passed, "tests_failed": failed,
                    "tests_skipped": 0,
                    "pass_rate_pct": (passed / (passed + failed) * 100
                                      if passed + failed else 0),
                    "pass_rate_of_defined_pct": (
                        passed / (passed + failed) * 100
                        if passed + failed else 0),
                    "assertions": None,
                    "assertions_source": "not counted",
                    "baseline_runs": 1, "flaky_runs_observed": 0,
                    "duration_seconds_median": None,
                    "duration_source": "not recorded"},
        "coverage": {"tool": "go test -cover",
                     "statements_total": None, "statements_missed": None,
                     "coverage_pct": coverage_pct, "modules": []},
        "test_quality": {"strengths": ["boundary + cap tests"],
                         "weaknesses": ["Subtract same-value only"]},
        "mutations": {"total_sampled": total, "killed": len(killed),
                      "survived": len(survived),
                      "infra_error": total - len(killed) - len(survived),
                      "timeout": 0, "kill_rate_pct": kill_rate,
                      "kill_rate_of_sampled_pct": kill_rate,
                      "kill_rate_formula": "killed/(killed+survived)",
                      "results": [{
                          "id": r["id"], "behaviour": r["behaviour"],
                          "break_applied": r["mutation"],
                          "result": r["result"].replace("-", "_"),
                          "exit_code": (int(r["exit"])
                                        if r["exit"].isdigit() else None),
                          "failing_count": None, "failing_tests": [],
                          "caught_by": [],
                          "prototype_status": (
                              "NOT_APPLICABLE_KILLED"
                              if r["result"] == "KILLED" else "ABSENT"),
                          "prototype": {"test_name": None,
                                        "green_on_original": None,
                                        "red_on_mutant": None,
                                        "single_failure": None},
                      } for r in rows]},
        "findings": [{
            "id": f"F{i+1}", "title": f"Survived mutation {r['id']}",
            "area": "go-sample", "behaviour": r["behaviour"],
            "source_type": "DOCUMENTED", "risk": "unguarded behaviour",
            "priority": "P1", "fixture_needed": "none: control sample",
            "evidence": [{"base": "AUDIT3_EXP",
                          "path": "evals/go-sample/evidence/proof.md",
                          "anchor": None}],
            "effect_if_broken": "defect ships undetected",
            "prototype_test": None, "status_headline": "OPEN",
            "status_app_only": "OPEN",
        } for i, r in enumerate(survived)],
        "owner_decisions": [], "suggestions": [],
        "inventory_summary": {"counting_method": "audit.config.json",
                              "behaviours_total": len(cfg["inventory"]),
                              "behaviours_with_no_test": len(survived),
                              "areas": []},
        "history": [], "pstack_skills": {}, "openspec": {},
        "agent_communication": {},
        "checkpoints": [{"gate": g, "result": "PENDING",
                         "reviewer_session": None}
                        for g in ("CP-A", "CP-B", "CP-C", "CP-D")],
        "same_vendor_reviewer_caveat": "proof run, no reviewer gate",
        "limits": ["A5a audit.yaml adapter (NIN-882) not merged: "
                   "generic config interface used",
                   "rating mapping provisional (A9 pending)",
                   "toy Go sample, 5 mutations"],
        "evidence_index": [],
    }
    pack_path = out_dir / "pack.json"
    pack_path.write_text(json.dumps(pack, indent=2) + "\n")
    val = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "report_pack.py"),
         "validate", str(pack_path)], capture_output=True, text=True,
        timeout=120)
    (out_dir / "pack-validate.log").write_text(val.stdout + val.stderr)
    # Recompute from captured evidence, independent of the pack build.
    log = (out_dir / "baseline.log").read_text()
    tsv = list(csv.DictReader((out_dir / "mutations.tsv").open(),
                              delimiter="\t"))
    recompute = {
        "baseline_pass_recomputed": len(re.findall(r"^--- PASS:", log, re.M)),
        "killed_recomputed": sum(r["result"] == "KILLED" for r in tsv),
        "survived_recomputed": sum(r["result"] == "SURVIVED" for r in tsv),
    }
    recompute["matches_pack"] = (
        recompute["baseline_pass_recomputed"] == passed
        and recompute["killed_recomputed"] == len(killed)
        and recompute["survived_recomputed"] == len(survived))
    result = {"framework": cfg["framework"], "baseline_exit": base.returncode,
              "tests_passed": passed, "tests_failed": failed,
              "coverage_pct": coverage_pct, "mutations": total,
              "killed": len(killed), "survived": len(survived),
              "survived_ids": [r["id"] for r in survived],
              "kill_rate_pct": kill_rate, "rating": label,
              "pack_validate_exit": val.returncode,
              "recompute": recompute}
    (out_dir / "proof.json").write_text(json.dumps(result, indent=2) + "\n")
    lines = [
        "# NIN-886 A3a Go framework proof (generated by run_proof.py)",
        "",
        f"Framework: {cfg['framework']}. Config-only: "
        "`audit.config.json` declares command/mutations/inventory; "
        "toolkit code unchanged (see PR diff).",
        "",
        f"Baseline: exit {base.returncode}, {passed} passed / "
        f"{failed} failed, coverage {coverage_pct}% "
        "(`evidence/baseline.log`).",
        f"Mutations: {len(killed)}/{total} killed, "
        f"survived {result['survived_ids']} "
        "(`evidence/mutations.tsv`); kill rate "
        f"{kill_rate:.0f}%, provisional rating {label}.",
        f"Pack: `evidence/pack.json`, report_pack validate exit "
        f"{val.returncode} (`evidence/pack-validate.log`).",
        f"Recompute from logs matches pack: "
        f"**{recompute['matches_pack']}** {recompute}.",
        "",
        "Limits: A5a (NIN-882) unmerged — generic config interface, "
        "re-express in audit.yaml after A5a; toy sample; rating "
        "provisional (A9).",
        "",
    ]
    (out_dir / "proof.md").write_text("\n".join(lines))
    print("\n".join(lines))
    return result


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else str(HERE / "evidence")
    res = run(out)
    ok = (res["baseline_exit"] == 0 and res["pack_validate_exit"] == 0
          and res["recompute"]["matches_pack"] and res["survived"] >= 1)
    sys.exit(0 if ok else 1)

#!/usr/bin/env python3
"""Blind-rerun protocol harness (A2 / NIN-890).

Prepares and enforces the blind rerun; it does NOT perform the rerun
and never marks A2 done. A second operator (not the seq2 operator)
re-audits using only the playbook/config; their findings freeze
(hash + timestamp) before any diff against seq2 is allowed.

Subcommands:
  init    --state STATE.json --operator ID --seq2-operator ID
          --target REPO --playbook PATH [--config PATH]
          Refuses operator == seq2 operator. Records operator
          identity, start time, playbook/config sha256, and the
          pre-registered tolerances. Status: NOT_RUN.
  freeze  --state STATE.json --findings FINDINGS.json
          Hashes + timestamps the blind findings. Refuses a second
          freeze (frozen is frozen) and findings whose declared
          operator differs from the registered operator.
  diff    --state STATE.json --reference SEQ2.json
          [--classifications CLASS.json] [--out DIFF.json]
          Refuses to run before freeze. Computes P0/P1 overlap,
          grade equality, score delta, mutation-set diff; every
          non-overlapping P0/P1 finding must be classified
          (missed / false_positive / judgement) or the diff FAILs.
          Verdict vs tolerances: overlap >= 80%, same grade,
          |score delta| <= 5.

Findings JSON shape: templates/blind-findings-skeleton.json.
Stdlib only, no network. Timestamps are self-reported (L0) until an
A8-L1 anchor receipt is attached to the state by the operator.
"""
import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = "blind-rerun/1.0"
TOLERANCES = {"p0p1_overlap_min_pct": 80.0, "same_grade": True,
              "score_delta_max": 5}
CLASSIFICATIONS = {"missed", "false_positive", "judgement"}


def _now():
    return datetime.now(timezone.utc).isoformat()


def _sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _save(path, record):
    Path(path).write_text(
        json.dumps(record, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")


def init_state(operator, seq2_operator, target, playbook, config=None):
    if not operator or not seq2_operator:
        raise ValueError("operator and seq2-operator are both required")
    if operator == seq2_operator:
        raise ValueError(
            "blind operator must differ from the seq2 operator "
            f"(both {operator!r}); A2 measures operator dependence")
    for label, path in (("playbook", playbook), ("config", config)):
        if path and not Path(path).is_file():
            raise ValueError(f"{label} {path} is not a file")
    return {
        "schema": SCHEMA, "status": "NOT_RUN",
        "operator": operator, "seq2_operator": seq2_operator,
        "target": target, "started_at": _now(),
        "playbook": {"path": playbook,
                     "sha256": _sha256_file(playbook)},
        "config": ({"path": config, "sha256": _sha256_file(config)}
                   if config else None),
        "tolerances_preregistered": dict(TOLERANCES),
        "blindness_attestation": (
            "operator must not read seq2 findings before freeze; "
            "this harness enforces freeze-before-diff ordering, it "
            "cannot prove what the operator read (limits)"),
        "freeze": None, "diff": None, "anchor_receipt": None,
        "proof_level": "L0 (self-reported timestamps; L1 needs an "
                       "A8-L1 anchor receipt)",
    }


def validate_findings(findings, label):
    problems = []
    if not isinstance(findings, dict):
        return [f"{label}: not a JSON object"]
    for key in ("operator", "grade", "score", "findings"):
        if key not in findings:
            problems.append(f"{label}: missing {key}")
    seen = set()
    for i, finding in enumerate(findings.get("findings") or []):
        fid = finding.get("id")
        if not fid:
            problems.append(f"{label}: finding {i} has no id")
        elif fid in seen:
            problems.append(f"{label}: duplicate finding id {fid}")
        seen.add(fid)
        if finding.get("severity") not in ("P0", "P1", "P2", "P3"):
            problems.append(
                f"{label}: finding {fid} severity must be P0..P3")
    if not isinstance(findings.get("score"), (int, float)):
        problems.append(f"{label}: score must be numeric")
    return problems


def freeze(state, findings_path):
    if state.get("freeze"):
        raise ValueError(
            "findings already frozen at "
            f"{state['freeze']['frozen_at']}; frozen is frozen — "
            "start a new state for a new attempt, keep this record")
    findings = _load(findings_path)
    problems = validate_findings(findings, "blind findings")
    if problems:
        raise ValueError("; ".join(problems))
    if findings["operator"] != state["operator"]:
        raise ValueError(
            f"findings operator {findings['operator']!r} != "
            f"registered blind operator {state['operator']!r}")
    state["freeze"] = {
        "findings_path": str(findings_path),
        "findings_sha256": _sha256_file(findings_path),
        "frozen_at": _now(),
        "finding_count": len(findings["findings"]),
    }
    state["status"] = "FROZEN"
    return state


def _p0p1(findings):
    return {f["id"]: f for f in findings["findings"]
            if f["severity"] in ("P0", "P1")}


def diff(state, reference, classifications=None):
    if not state.get("freeze"):
        raise ValueError(
            "refusing to diff before freeze: blind findings must be "
            "frozen (hash + timestamp) before seq2 is read")
    blind = _load(state["freeze"]["findings_path"])
    if _sha256_file(state["freeze"]["findings_path"]) != \
            state["freeze"]["findings_sha256"]:
        raise ValueError(
            "blind findings file changed after freeze (hash "
            "mismatch); diff against a moved target is invalid")
    problems = validate_findings(reference, "reference (seq2)")
    if problems:
        raise ValueError("; ".join(problems))
    classifications = classifications or {}
    blind_p, ref_p = _p0p1(blind), _p0p1(reference)
    union = set(blind_p) | set(ref_p)
    overlap = set(blind_p) & set(ref_p)
    overlap_pct = (100.0 * len(overlap) / len(union)) if union else 100.0
    non_overlap = sorted(union - overlap)
    unclassified = [fid for fid in non_overlap
                    if classifications.get(fid) not in CLASSIFICATIONS]
    blind_mut = set(blind.get("mutations") or [])
    ref_mut = set(reference.get("mutations") or [])
    score_delta = abs(float(blind["score"]) - float(reference["score"]))
    tol = state["tolerances_preregistered"]
    checks = {
        "p0p1_overlap_pct": round(overlap_pct, 1),
        "overlap_ok": overlap_pct >= tol["p0p1_overlap_min_pct"],
        "grade_blind": blind["grade"], "grade_reference": reference["grade"],
        "grade_ok": blind["grade"] == reference["grade"],
        "score_blind": blind["score"],
        "score_reference": reference["score"],
        "score_delta": score_delta,
        "score_ok": score_delta <= tol["score_delta_max"],
        "mutations_only_blind": sorted(blind_mut - ref_mut),
        "mutations_only_reference": sorted(ref_mut - blind_mut),
        "non_overlap_classified": {
            fid: classifications.get(fid) for fid in non_overlap},
        "unclassified": unclassified,
    }
    verdict = ("PASS" if checks["overlap_ok"] and checks["grade_ok"]
               and checks["score_ok"] and not unclassified else "FAIL")
    record = {"schema": SCHEMA, "kind": "blind-diff", "at": _now(),
              "operator": state["operator"],
              "freeze_sha256": state["freeze"]["findings_sha256"],
              "frozen_at": state["freeze"]["frozen_at"],
              "checks": checks, "verdict": verdict,
              "tolerances": tol}
    state["diff"] = {"verdict": verdict, "at": record["at"]}
    state["status"] = "DIFFED"
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("init")
    p.add_argument("--state", required=True)
    p.add_argument("--operator", required=True)
    p.add_argument("--seq2-operator", required=True)
    p.add_argument("--target", required=True)
    p.add_argument("--playbook", required=True)
    p.add_argument("--config", default=None)
    p = sub.add_parser("freeze")
    p.add_argument("--state", required=True)
    p.add_argument("--findings", required=True)
    p = sub.add_parser("diff")
    p.add_argument("--state", required=True)
    p.add_argument("--reference", required=True)
    p.add_argument("--classifications", default=None)
    p.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            if Path(args.state).exists():
                raise ValueError(
                    f"state {args.state} already exists; refusing to "
                    "overwrite a blind-rerun record")
            state = init_state(args.operator, args.seq2_operator,
                               args.target, args.playbook, args.config)
            _save(args.state, state)
            print(json.dumps(state, indent=2, sort_keys=True))
            return 0
        state = _load(args.state)
        if args.command == "freeze":
            freeze(state, args.findings)
            _save(args.state, state)
            print(json.dumps(state["freeze"], indent=2,
                             sort_keys=True))
            return 0
        classifications = (_load(args.classifications)
                           if args.classifications else None)
        record = diff(state, _load(args.reference), classifications)
        _save(args.state, state)
        text = json.dumps(record, indent=2, sort_keys=True)
        if args.out:
            Path(args.out).write_text(text + "\n", encoding="utf-8")
        print(text)
        return 0 if record["verdict"] == "PASS" else 1
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

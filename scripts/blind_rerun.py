#!/usr/bin/env python3
"""A2 blind-rerun harness (NIN-890): freeze findings, then diff.

Protocol: docs/a2-blind-rerun-protocol.md. The second operator
audits from the playbook only, freezes their findings (this tool
stamps frozen_at + a sha256 over the canonical findings payload),
and only then may anyone diff against the seq2 baseline. The diff
enforces the A2 tolerances from 02-actionable-recommendations:

- P0/P1 finding overlap >= 80% (Jaccard over finding keys;
  baseline recall is also reported),
- rating label identical,
- |score difference| <= 5,
- every non-overlapping P0/P1 finding classified as one of
  missed / false_positive / judgement,
- rerun operator != seq2 operator,
- freeze hash verifies and frozen_at precedes the diff.

Mutation sets are diffed and reported; a mutation-set difference
is disclosed, not auto-failed (selection is judgement), but it is
never hidden.

This tool does not make a run blind. Blindness is procedural
(operator assignment, no access to seq2 findings before freeze);
the freeze record is the evidence that can be checked afterwards.

Usage:
  blind_rerun.py freeze --in findings.json --out frozen.json
  blind_rerun.py diff --baseline seq2.json --rerun frozen.json \
      --seq2-operator OPERATOR_ID \
      [--classifications classifications.json] [--out diff.json]

Exit 0 only when every tolerance passes. Stdlib only.
"""
import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

CLASSIFICATIONS = ("missed", "false_positive", "judgement")
SEVERITIES = ("P0", "P1", "P2", "P3")
CORE_FIELDS = ("operator_id", "started_at", "rating", "score_100",
               "findings", "mutations")
OVERLAP_MIN_PCT = 80.0
SCORE_DIFF_MAX = 5.0


class BlindRerunError(ValueError):
    pass


def _canonical(payload):
    return json.dumps(payload, sort_keys=True,
                      separators=(",", ":"), ensure_ascii=False)


def payload_hash(record):
    core = {k: record.get(k) for k in CORE_FIELDS}
    return hashlib.sha256(_canonical(core).encode()).hexdigest()


def validate_record(record, label):
    if not isinstance(record, dict):
        raise BlindRerunError(f"{label}: record must be a JSON object")
    for field in ("operator_id", "started_at", "rating"):
        if not record.get(field):
            raise BlindRerunError(f"{label}: {field} is required")
    score = record.get("score_100")
    if not isinstance(score, (int, float)) or isinstance(score, bool):
        raise BlindRerunError(f"{label}: score_100 must be a number")
    findings = record.get("findings")
    if not isinstance(findings, list):
        raise BlindRerunError(f"{label}: findings must be a list")
    seen = set()
    for f in findings:
        if not isinstance(f, dict) or not f.get("key"):
            raise BlindRerunError(
                f"{label}: every finding needs a stable key")
        if f.get("severity") not in SEVERITIES:
            raise BlindRerunError(
                f"{label}: finding {f['key']} severity must be "
                f"one of {SEVERITIES}")
        if f["key"] in seen:
            raise BlindRerunError(
                f"{label}: duplicate finding key {f['key']}")
        seen.add(f["key"])
    mutations = record.get("mutations", [])
    if not isinstance(mutations, list):
        raise BlindRerunError(f"{label}: mutations must be a list")
    for m in mutations:
        if not isinstance(m, dict) or not m.get("id") \
                or not m.get("result"):
            raise BlindRerunError(
                f"{label}: every mutation needs id and result")
    return record


def freeze(record, now=None):
    """Return a frozen copy: frozen_at + findings_sha256 stamped.

    Refuses to re-freeze an already frozen record (a second freeze
    would silently move the anchor)."""
    validate_record(record, "freeze input")
    if record.get("frozen_at") or record.get("findings_sha256"):
        raise BlindRerunError(
            "record is already frozen; refusing to re-freeze")
    frozen = dict(record)
    frozen["frozen_at"] = (now or datetime.now(timezone.utc)
                           ).isoformat()
    frozen["findings_sha256"] = payload_hash(frozen)
    return frozen


def verify_frozen(record, label="rerun"):
    validate_record(record, label)
    if not record.get("frozen_at"):
        raise BlindRerunError(
            f"{label}: not frozen (no frozen_at); freeze before "
            "any diff so the freeze precedes comparison")
    recorded = record.get("findings_sha256")
    if not recorded:
        raise BlindRerunError(f"{label}: no findings_sha256 recorded")
    if recorded != payload_hash(record):
        raise BlindRerunError(
            f"{label}: findings_sha256 does not match payload; "
            "findings were edited after freeze")
    return record


def _p0p1_keys(record):
    return {f["key"] for f in record["findings"]
            if f["severity"] in ("P0", "P1")}


def diff_records(baseline, rerun, seq2_operator,
                 classifications=None, now=None):
    """Return (ok, report). Raises BlindRerunError on malformed or
    unprovable input (fail closed, never a silent pass)."""
    validate_record(baseline, "baseline")
    verify_frozen(rerun, "rerun")
    classifications = classifications or {}
    if not seq2_operator:
        raise BlindRerunError("seq2 operator id is required")
    diff_at = now or datetime.now(timezone.utc)
    frozen_at = datetime.fromisoformat(
        rerun["frozen_at"].replace("Z", "+00:00"))
    if frozen_at.tzinfo is None:
        raise BlindRerunError("rerun frozen_at must carry a timezone")

    base_keys, rerun_keys = _p0p1_keys(baseline), _p0p1_keys(rerun)
    union = base_keys | rerun_keys
    overlap_pct = (100.0 * len(base_keys & rerun_keys) / len(union)
                   if union else 100.0)
    recall_pct = (100.0 * len(base_keys & rerun_keys) / len(base_keys)
                  if base_keys else 100.0)
    non_overlap = sorted(union - (base_keys & rerun_keys))
    unclassified = [k for k in non_overlap
                    if classifications.get(k) not in CLASSIFICATIONS]
    score_diff = abs(float(baseline["score_100"])
                     - float(rerun["score_100"]))
    base_mut = {m["id"]: m["result"]
                for m in baseline.get("mutations", [])}
    rerun_mut = {m["id"]: m["result"]
                 for m in rerun.get("mutations", [])}
    mutation_diff = {
        "only_baseline": sorted(set(base_mut) - set(rerun_mut)),
        "only_rerun": sorted(set(rerun_mut) - set(base_mut)),
        "result_changed": sorted(
            k for k in set(base_mut) & set(rerun_mut)
            if base_mut[k] != rerun_mut[k]),
    }
    checks = {
        "operator_distinct": rerun["operator_id"] != seq2_operator,
        "freeze_precedes_diff": frozen_at <= diff_at,
        "p0p1_overlap_ge_80pct": overlap_pct >= OVERLAP_MIN_PCT,
        "rating_identical": baseline["rating"] == rerun["rating"],
        "score_diff_le_5": score_diff <= SCORE_DIFF_MAX,
        "non_overlap_classified": not unclassified,
    }
    report = {
        "tool": "blind_rerun diff (NIN-890 A2)",
        "diff_at": diff_at.isoformat(),
        "baseline_operator": baseline["operator_id"],
        "rerun_operator": rerun["operator_id"],
        "rerun_started_at": rerun["started_at"],
        "rerun_frozen_at": rerun["frozen_at"],
        "rerun_findings_sha256": rerun["findings_sha256"],
        "p0p1_baseline": sorted(base_keys),
        "p0p1_rerun": sorted(rerun_keys),
        "p0p1_overlap_pct_jaccard": round(overlap_pct, 2),
        "p0p1_baseline_recall_pct": round(recall_pct, 2),
        "non_overlap": non_overlap,
        "classifications": {k: classifications.get(k)
                            for k in non_overlap},
        "unclassified": unclassified,
        "rating_baseline": baseline["rating"],
        "rating_rerun": rerun["rating"],
        "score_baseline": baseline["score_100"],
        "score_rerun": rerun["score_100"],
        "score_diff": score_diff,
        "mutation_diff": mutation_diff,
        "checks": checks,
        "result": "PASS" if all(checks.values()) else "FAIL",
    }
    return report["result"] == "PASS", report


def _load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("freeze", help="stamp frozen_at + hash")
    p.add_argument("--in", dest="inp", required=True)
    p.add_argument("--out", required=True)
    p = sub.add_parser("diff", help="diff frozen rerun vs baseline")
    p.add_argument("--baseline", required=True)
    p.add_argument("--rerun", required=True)
    p.add_argument("--seq2-operator", required=True)
    p.add_argument("--classifications", default=None,
                   help="JSON object: finding key -> missed | "
                        "false_positive | judgement")
    p.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    try:
        if args.command == "freeze":
            frozen = freeze(_load(args.inp))
            Path(args.out).write_text(
                json.dumps(frozen, indent=2, ensure_ascii=False)
                + "\n", encoding="utf-8")
            print(f"frozen_at {frozen['frozen_at']}")
            print(f"findings_sha256 {frozen['findings_sha256']}")
            return 0
        classifications = (_load(args.classifications)
                           if args.classifications else {})
        ok, report = diff_records(_load(args.baseline),
                                  _load(args.rerun),
                                  args.seq2_operator,
                                  classifications)
        text = json.dumps(report, indent=2, ensure_ascii=False)
        if args.out:
            Path(args.out).write_text(text + "\n", encoding="utf-8")
        print(text)
        return 0 if ok else 1
    except (BlindRerunError, OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

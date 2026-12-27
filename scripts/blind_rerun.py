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
  missed / false_positive / judgement (judgement carries a
  rationale and a severity-anchor reference),
- rerun operator != seq2 operator, and the baseline operator
  matches the declared seq2 operator,
- freeze hash verifies and frozen_at precedes the diff.

New records (NIN-912) must also carry a
boundary_probe_attestation and a severity_anchor_version, both
inside the freeze hash, and a severity_basis on every P0/P1
finding. The harness checks shapes only; it cannot judge whether
probes were honest or a severity grade is right. A baseline
missing any of the new fields (attestation, anchor version, or
a severity_basis on a P0/P1 finding) is legacy: still readable
by diff, marked legacy with reasons in the report, and the
protocol_current check fails, so it cannot claim a pass under
the new protocol even when every tolerance check passes.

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
               "findings", "mutations",
               "boundary_probe_attestation",
               "severity_anchor_version")
PROBE_CLASSES = ("absent", "explicit_null", "correct_type_empty",
                 "wrong_type_falsy", "wrong_type_truthy",
                 "nested_wrong_shape", "empty_collection",
                 "key_absent", "empty_value", "fallback_exhausted")
SEVERITY_BASIS_FIELDS = ("damage", "reachability", "evidence_gap",
                         "compensating_guard")
CURRENT_SEVERITY_ANCHOR = "a2-severity-anchor-v1"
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


def _is_nonempty_str(value):
    return isinstance(value, str) and bool(value.strip())


def _parse_ts(value, label, field):
    if not _is_nonempty_str(value):
        raise BlindRerunError(
            f"{label}: {field} must be an ISO timestamp string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise BlindRerunError(
            f"{label}: {field} is not a parseable ISO timestamp")
    if parsed.tzinfo is None:
        raise BlindRerunError(
            f"{label}: {field} must carry a timezone")
    return parsed


def _validate_attestation(record, label, require):
    attestation = record.get("boundary_probe_attestation")
    if attestation is None:
        if require:
            raise BlindRerunError(
                f"{label}: boundary_probe_attestation is required "
                "for new records (NIN-912)")
        return
    if not isinstance(attestation, dict):
        raise BlindRerunError(
            f"{label}: boundary_probe_attestation must be an object")
    entries = attestation.get("entries_checked")
    if not isinstance(entries, int) or isinstance(entries, bool) \
            or entries < 0:
        raise BlindRerunError(
            f"{label}: attestation entries_checked must be a "
            "non-negative integer")
    classes = attestation.get("classes_probed")
    if not isinstance(classes, list) or any(
            c not in PROBE_CLASSES for c in classes):
        raise BlindRerunError(
            f"{label}: attestation classes_probed must be a list "
            f"drawn from {PROBE_CLASSES}")
    if len(set(classes)) != len(classes):
        raise BlindRerunError(
            f"{label}: attestation classes_probed must not "
            "contain duplicates")
    if entries > 0 and not classes:
        raise BlindRerunError(
            f"{label}: attestation entries_checked is {entries} "
            "but classes_probed is empty; probed entries must "
            "name the classes actually probed")
    if entries == 0 and classes:
        raise BlindRerunError(
            f"{label}: attestation entries_checked is 0 but "
            "classes_probed is non-empty; no entries checked "
            "means no classes probed")
    if not _is_nonempty_str(attestation.get("evidence_pointer")):
        raise BlindRerunError(
            f"{label}: attestation evidence_pointer must be a "
            "non-empty string")
    if entries == 0 and not _is_nonempty_str(
            attestation.get("not_probed_reason")):
        raise BlindRerunError(
            f"{label}: attestation entries_checked is 0 but no "
            "not_probed_reason is recorded")


def _validate_anchor_version(record, label, require):
    version = record.get("severity_anchor_version")
    if version is None:
        if require:
            raise BlindRerunError(
                f"{label}: severity_anchor_version is required "
                "for new records (NIN-912)")
        return
    if not _is_nonempty_str(version):
        raise BlindRerunError(
            f"{label}: severity_anchor_version must be a "
            "non-empty string")
    if require and version != CURRENT_SEVERITY_ANCHOR:
        raise BlindRerunError(
            f"{label}: severity_anchor_version must be the "
            f"current anchor {CURRENT_SEVERITY_ANCHOR!r} for "
            "new records; grading under a self-chosen anchor "
            "version is not accepted")


def validate_record(record, label, require_new_fields=False):
    """Validate record shape. require_new_fields=True (freeze and
    the rerun side of a diff) demands the NIN-912 fields:
    boundary_probe_attestation, severity_anchor_version and a
    severity_basis on every P0/P1 finding. A legacy baseline is
    validated without them; if present, their shape is still
    checked."""
    if not isinstance(record, dict):
        raise BlindRerunError(f"{label}: record must be a JSON object")
    for field in ("operator_id", "started_at", "rating"):
        if not record.get(field):
            raise BlindRerunError(f"{label}: {field} is required")
    _parse_ts(record.get("started_at"), label, "started_at")
    score = record.get("score_100")
    if not isinstance(score, (int, float)) or isinstance(score, bool):
        raise BlindRerunError(f"{label}: score_100 must be a number")
    if not 0 <= score <= 100:
        raise BlindRerunError(
            f"{label}: score_100 must be within 0-100")
    findings = record.get("findings")
    if not isinstance(findings, list):
        raise BlindRerunError(f"{label}: findings must be a list")
    seen = set()
    for f in findings:
        if not isinstance(f, dict) \
                or not _is_nonempty_str(f.get("key")):
            raise BlindRerunError(
                f"{label}: every finding needs a stable "
                "string key")
        if f.get("severity") not in SEVERITIES:
            raise BlindRerunError(
                f"{label}: finding {f['key']} severity must be "
                f"one of {SEVERITIES}")
        if require_new_fields and f["severity"] in ("P0", "P1"):
            basis = f.get("severity_basis")
            if not isinstance(basis, dict) or any(
                    not _is_nonempty_str(basis.get(field))
                    for field in SEVERITY_BASIS_FIELDS):
                raise BlindRerunError(
                    f"{label}: finding {f['key']} is "
                    f"{f['severity']} but severity_basis must "
                    f"carry non-empty {SEVERITY_BASIS_FIELDS}")
        if f["key"] in seen:
            raise BlindRerunError(
                f"{label}: duplicate finding key {f['key']}")
        seen.add(f["key"])
    mutations = record.get("mutations", [])
    if not isinstance(mutations, list):
        raise BlindRerunError(f"{label}: mutations must be a list")
    seen_mutations = set()
    for m in mutations:
        if not isinstance(m, dict) \
                or not _is_nonempty_str(m.get("id")) \
                or not m.get("result"):
            raise BlindRerunError(
                f"{label}: every mutation needs a string id "
                "and a result")
        if m["id"] in seen_mutations:
            raise BlindRerunError(
                f"{label}: duplicate mutation id {m['id']}")
        seen_mutations.add(m["id"])
    _validate_attestation(record, label, require_new_fields)
    _validate_anchor_version(record, label, require_new_fields)
    return record


def freeze(record, now=None):
    """Return a frozen copy: frozen_at + findings_sha256 stamped.

    Refuses to re-freeze an already frozen record (a second freeze
    would silently move the anchor)."""
    validate_record(record, "freeze input",
                    require_new_fields=True)
    if record.get("frozen_at") or record.get("findings_sha256"):
        raise BlindRerunError(
            "record is already frozen; refusing to re-freeze")
    frozen = dict(record)
    frozen["frozen_at"] = (now or datetime.now(timezone.utc)
                           ).isoformat()
    frozen["findings_sha256"] = payload_hash(frozen)
    return frozen


def verify_frozen(record, label="rerun"):
    validate_record(record, label, require_new_fields=True)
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
    frozen_at = _parse_ts(record.get("frozen_at"), label,
                          "frozen_at")
    started_at = _parse_ts(record.get("started_at"), label,
                           "started_at")
    if started_at > frozen_at:
        raise BlindRerunError(
            f"{label}: started_at is after frozen_at; the record "
            "claims to have started after it was frozen")
    return record


def _p0p1_keys(record):
    return {f["key"] for f in record["findings"]
            if f["severity"] in ("P0", "P1")}


def _baseline_legacy_reasons(baseline):
    """New-protocol fields a baseline is missing, if any.

    Partial-new counts as legacy: an attestation without an
    anchor version, or either without a severity_basis on every
    P0/P1 finding, is not a new-protocol baseline."""
    reasons = []
    if not baseline.get("boundary_probe_attestation"):
        reasons.append("boundary_probe_attestation")
    if not baseline.get("severity_anchor_version"):
        reasons.append("severity_anchor_version")
    for f in baseline["findings"]:
        if f["severity"] in ("P0", "P1"):
            basis = f.get("severity_basis")
            if not isinstance(basis, dict) or any(
                    not _is_nonempty_str(basis.get(field))
                    for field in SEVERITY_BASIS_FIELDS):
                reasons.append(
                    f"severity_basis:{f['key']}")
    return reasons


def _normalise_classifications(classifications, non_overlap,
                               anchor_version):
    """Return (normalised, unclassified, legacy_string_keys).

    New shape: {class, rationale, anchor_ref}; judgement needs
    rationale + an anchor_ref equal to the rerun record's
    severity_anchor_version (a judgement graded under some other
    anchor does not adjudicate this diff), missed/false_positive
    need rationale. A bare legacy string is accepted for
    missed/false_positive only and reported; a bare "judgement"
    string is unclassified because it carries no anchor
    reasoning."""
    normalised, unclassified, legacy = {}, [], []
    for key in non_overlap:
        raw = classifications.get(key)
        cls = None
        if isinstance(raw, str):
            legacy.append(key)
            if raw in ("missed", "false_positive"):
                cls = raw
        elif isinstance(raw, dict):
            candidate = raw.get("class")
            if candidate == "judgement":
                if _is_nonempty_str(raw.get("rationale")) and \
                        raw.get("anchor_ref") == anchor_version:
                    cls = candidate
            elif candidate in ("missed", "false_positive"):
                if _is_nonempty_str(raw.get("rationale")):
                    cls = candidate
        normalised[key] = cls
        if cls is None:
            unclassified.append(key)
    return normalised, unclassified, legacy


def diff_records(baseline, rerun, seq2_operator,
                 classifications=None, now=None):
    """Return (ok, report). Raises BlindRerunError on malformed or
    unprovable input (fail closed, never a silent pass)."""
    validate_record(baseline, "baseline")
    verify_frozen(rerun, "rerun")
    classifications = classifications or {}
    if not isinstance(classifications, dict):
        raise BlindRerunError(
            "classifications must be a JSON object mapping "
            "finding key to classification")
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
    normalised, unclassified, legacy_keys = \
        _normalise_classifications(
            classifications, non_overlap,
            rerun.get("severity_anchor_version"))
    baseline_legacy_reasons = _baseline_legacy_reasons(baseline)
    baseline_legacy = bool(baseline_legacy_reasons)
    baseline_anchor = baseline.get("severity_anchor_version")
    anchor_same = (baseline_anchor is None
                   or baseline_anchor
                   == rerun.get("severity_anchor_version"))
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
        "baseline_operator_matches":
            baseline["operator_id"] == seq2_operator,
        "freeze_precedes_diff": frozen_at <= diff_at,
        "p0p1_overlap_ge_80pct": overlap_pct >= OVERLAP_MIN_PCT,
        "rating_identical": baseline["rating"] == rerun["rating"],
        "score_diff_le_5": score_diff <= SCORE_DIFF_MAX,
        "non_overlap_classified": not unclassified,
        "severity_anchor_same_version": anchor_same,
        # Tolerances can all pass against a legacy baseline;
        # protocol_current keeps that from reading as a
        # new-protocol PASS. The tolerance checks above stay
        # visible separately in the report.
        "protocol_current": not baseline_legacy,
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
        "classifications": normalised,
        "classifications_legacy_string": legacy_keys,
        "unclassified": unclassified,
        "baseline_legacy": baseline_legacy,
        "baseline_legacy_reasons": baseline_legacy_reasons,
        "baseline_legacy_no_attestation":
            "boundary_probe_attestation"
            in baseline_legacy_reasons,
        "baseline_severity_anchor_version": baseline_anchor,
        "rerun_severity_anchor_version":
            rerun.get("severity_anchor_version"),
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
                   help="JSON object: finding key -> "
                        "{class, rationale, anchor_ref} "
                        "(judgement needs rationale + anchor_ref "
                        "equal to the rerun severity_anchor_version; "
                        "bare missed/false_positive strings are "
                        "legacy-accepted and reported)")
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

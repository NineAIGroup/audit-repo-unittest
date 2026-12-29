#!/usr/bin/env python3
"""A2 blind-rerun harness (NIN-890): freeze findings, then diff.

Protocol: docs/a2-blind-rerun-protocol.md. The second operator
audits from the playbook only, freezes their findings (this tool
stamps frozen_at + a sha256 over the canonical findings payload),
and only then may anyone diff against the seq2 baseline. The diff
enforces the A2 tolerances from 02-actionable-recommendations:

- P0/P1 baseline recall >= 80% (share of baseline P0/P1 keys
  the rerun also found; a baseline with zero P0/P1 findings has
  undefined recall and fails this check closed — it cannot
  claim a pass, an adjudicator decides outside the harness;
  Jaccard overlap, precision and raw counts are reported as
  auxiliary figures, not gated — see
  docs/a2-blind-rerun-protocol.md "Threshold" for why recall
  is primary and what that does not solve),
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
finding. New records (NIN-927) must also carry an
edge_input_checklist (edge-input-v1) declaring every checklist
item probed (with an evidence pointer) or not_applicable (with
a reason), also inside the freeze hash. The harness checks
shapes only; it cannot judge whether
probes were honest or a severity grade is right. A baseline
missing any of the new fields (attestation, anchor version, a
current edge_input_checklist, or a severity_basis on a P0/P1
finding) is legacy: still readable
by diff, marked legacy with reasons in the report, and the
protocol_current check fails, so it cannot claim a pass under
the new protocol even when every tolerance check passes.

Mutation sets are diffed and reported; a mutation-set difference
is disclosed, not auto-failed (selection is judgement), but it is
never hidden. Mutation ids are canonicalised for the diff
(M1 / m-1 / MUT_001 all become M01) so naming style alone does
not manufacture a set difference; canonicalisation unifies
naming only and never proves two ids denote the same mutation
definition — different sets or definitions must still be
disclosed, and two ids in one record that canonicalise to the
same id are refused rather than silently merged.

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
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

CLASSIFICATIONS = ("missed", "false_positive", "judgement")
SEVERITIES = ("P0", "P1", "P2", "P3")
CORE_FIELDS = ("operator_id", "started_at", "rating", "score_100",
               "findings", "mutations",
               "boundary_probe_attestation",
               "severity_anchor_version",
               "edge_input_checklist")
PROBE_CLASSES = ("absent", "explicit_null", "correct_type_empty",
                 "wrong_type_falsy", "wrong_type_truthy",
                 "nested_wrong_shape", "empty_collection",
                 "key_absent", "empty_value", "fallback_exhausted")
SEVERITY_BASIS_FIELDS = ("damage", "reachability", "evidence_gap",
                         "compensating_guard")
CURRENT_SEVERITY_ANCHOR = "a2-severity-anchor-v1"
CURRENT_EDGE_CHECKLIST = "edge-input-v1"
EDGE_CHECKLIST_ITEMS = (
    "falsy_null", "falsy_false", "falsy_zero",
    "falsy_empty_string", "falsy_empty_list", "falsy_empty_object",
    "empty_collection_lookup", "empty_map_lookup",
    "empty_string_key_lookup",
    "type_confusion_bool_int", "type_confusion_string_number",
    "type_confusion_object_array",
    "missing_field_vs_null_field",
    "boundary_min", "boundary_max", "boundary_off_by_one")
EDGE_CHECKLIST_STATUSES = ("probed", "not_applicable")
BASELINE_RECALL_MIN_PCT = 80.0
SCORE_DIFF_MAX = 5.0
# Below this many baseline P0/P1 findings, one miss moves recall
# by more than 20 points; the report flags the granularity.
SMALL_DENOMINATOR_BELOW = 5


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


_NUMERIC_MUTATION_RE = re.compile(
    r"(?i)(?:m|mut|mutation)[\s_\-]*0*(\d+)")


def canonical_mutation_id(raw):
    """Canonical mutation id for diffing.

    Numeric scheme spellings collapse to M + number zero-padded
    to at least two digits: M1, M01, m-1, MUT_001 and
    "mutation 1" all become M01; M0 becomes M00 and M100 stays
    M100. A bare number with no M/mut/mutation prefix is not a
    numeric-scheme id and is not merged: "1" and "01" stay
    distinct. Any other id
    is normalised by stripping surrounding whitespace,
    upper-casing, and collapsing each run of space/underscore/
    hyphen separators to a single hyphen (foo_bar and FOO-BAR
    both become FOO-BAR); other characters are preserved.
    Canonicalisation unifies naming only: it does not prove two
    ids denote the same mutation definition."""
    if not _is_nonempty_str(raw):
        raise BlindRerunError(
            "mutation id must be a non-empty string")
    stripped = raw.strip()
    match = _NUMERIC_MUTATION_RE.fullmatch(stripped)
    if match:
        digits = match.group(1)
        if len(digits) > 9:
            raise BlindRerunError(
                f"mutation id {raw!r} has an implausibly long "
                "numeric part; refusing to canonicalise it")
        return f"M{int(digits):02d}"
    canonical = re.sub(r"[\s_\-]+", "-", stripped.upper()).strip("-")
    if not canonical:
        raise BlindRerunError(
            f"mutation id {raw!r} canonicalises to nothing")
    return canonical


def _validate_edge_checklist(record, label, require):
    checklist = record.get("edge_input_checklist")
    if checklist is None:
        if require:
            raise BlindRerunError(
                f"{label}: edge_input_checklist is required "
                "for new records (NIN-927)")
        return
    if not isinstance(checklist, dict):
        raise BlindRerunError(
            f"{label}: edge_input_checklist must be an object")
    if set(checklist) - {"version", "items"}:
        raise BlindRerunError(
            f"{label}: edge_input_checklist has unknown fields "
            f"{sorted(set(checklist) - {'version', 'items'})}")
    version = checklist.get("version")
    if not _is_nonempty_str(version):
        raise BlindRerunError(
            f"{label}: edge_input_checklist version must be a "
            "non-empty string")
    if version != CURRENT_EDGE_CHECKLIST:
        if require:
            raise BlindRerunError(
                f"{label}: edge_input_checklist version must be "
                f"the current checklist {CURRENT_EDGE_CHECKLIST!r} "
                "for new records")
        # Legacy baseline carrying an older checklist version:
        # its item shape belongs to that version, so do not
        # validate items against the current item set. The
        # legacy reason is recorded by
        # _baseline_legacy_reasons and protocol_current fails.
        # A current-version checklist with a bad shape still
        # errors below.
        return
    items = checklist.get("items")
    if not isinstance(items, list):
        raise BlindRerunError(
            f"{label}: edge_input_checklist items must be a list")
    seen = {}
    for item in items:
        if not isinstance(item, dict):
            raise BlindRerunError(
                f"{label}: every edge_input_checklist item must "
                "be an object")
        if set(item) - {"item_id", "status", "evidence_pointer",
                        "reason"}:
            raise BlindRerunError(
                f"{label}: edge_input_checklist item has unknown "
                f"fields {sorted(set(item) - {'item_id', 'status', 'evidence_pointer', 'reason'})}")
        item_id = item.get("item_id")
        if item_id not in EDGE_CHECKLIST_ITEMS:
            raise BlindRerunError(
                f"{label}: unknown edge_input_checklist item "
                f"{item_id!r}; items come from "
                f"{EDGE_CHECKLIST_ITEMS}")
        if item_id in seen:
            raise BlindRerunError(
                f"{label}: duplicate edge_input_checklist item "
                f"{item_id}")
        status = item.get("status")
        if status not in EDGE_CHECKLIST_STATUSES:
            raise BlindRerunError(
                f"{label}: edge_input_checklist item {item_id} "
                f"status must be one of {EDGE_CHECKLIST_STATUSES}")
        if status == "probed" and not _is_nonempty_str(
                item.get("evidence_pointer")):
            raise BlindRerunError(
                f"{label}: edge_input_checklist item {item_id} "
                "is probed but carries no evidence_pointer to "
                "the probe rows")
        if status == "not_applicable" and not _is_nonempty_str(
                item.get("reason")):
            raise BlindRerunError(
                f"{label}: edge_input_checklist item {item_id} "
                "is not_applicable but carries no reason")
        # Evidence and reason are mutually exclusive: a probed
        # item carrying a not-applicable reason (or vice versa)
        # is an incoherent declaration, not extra detail.
        if status == "probed" and _is_nonempty_str(
                item.get("reason")):
            raise BlindRerunError(
                f"{label}: edge_input_checklist item {item_id} "
                "is probed but also carries a reason; probed "
                "items carry evidence_pointer only")
        if status == "not_applicable" and _is_nonempty_str(
                item.get("evidence_pointer")):
            raise BlindRerunError(
                f"{label}: edge_input_checklist item {item_id} "
                "is not_applicable but also carries an "
                "evidence_pointer; not_applicable items carry "
                "reason only")
        seen[item_id] = status
    missing = [i for i in EDGE_CHECKLIST_ITEMS if i not in seen]
    if missing:
        raise BlindRerunError(
            f"{label}: edge_input_checklist is missing items "
            f"{missing}; every item must be declared probed or "
            "not_applicable")
    # Coherence with the attestation, both directions:
    # entries_checked == 0 means no structured entry point was
    # probed, so no checklist item may claim probed; and
    # entries_checked > 0 with every item not_applicable claims
    # entries were checked yet nothing was probed, which is
    # equally incoherent. (Individual items may still be
    # not_applicable when entries were checked.)
    attestation = record.get("boundary_probe_attestation")
    entries = (attestation.get("entries_checked")
               if isinstance(attestation, dict) else None)
    probed = sorted(i for i, s in seen.items() if s == "probed")
    if entries == 0 and probed:
        raise BlindRerunError(
            f"{label}: attestation entries_checked is 0 but "
            f"edge_input_checklist claims probed {probed}; "
            "no entries checked means nothing was probed")
    if isinstance(entries, int) and entries > 0 and not probed:
        raise BlindRerunError(
            f"{label}: attestation entries_checked is {entries} "
            "but every edge_input_checklist item is "
            "not_applicable; checked entries must probe at "
            "least one checklist item")


def validate_record(record, label, require_new_fields=False):
    """Validate record shape. require_new_fields=True (freeze and
    the rerun side of a diff) demands the NIN-912 fields
    (boundary_probe_attestation, severity_anchor_version and a
    severity_basis on every P0/P1 finding) and the NIN-927
    edge_input_checklist at the current version. A legacy
    baseline is validated without them; if present, their shape
    is still checked."""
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
    seen_mutations = {}
    for m in mutations:
        if not isinstance(m, dict) \
                or not _is_nonempty_str(m.get("id")) \
                or not m.get("result"):
            raise BlindRerunError(
                f"{label}: every mutation needs a string id "
                "and a result")
        canonical = canonical_mutation_id(m["id"])
        if canonical in seen_mutations:
            # Fail closed: two ids in one record that
            # canonicalise together may be two different
            # mutations wearing one name; never merge silently.
            raise BlindRerunError(
                f"{label}: mutation ids "
                f"{seen_mutations[canonical]!r} and {m['id']!r} "
                f"both canonicalise to {canonical}; refusing "
                "to merge them silently")
        seen_mutations[canonical] = m["id"]
    _validate_attestation(record, label, require_new_fields)
    _validate_anchor_version(record, label, require_new_fields)
    _validate_edge_checklist(record, label, require_new_fields)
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
    anchor version, either without a severity_basis on every
    P0/P1 finding, or no current edge_input_checklist, is not a
    new-protocol baseline."""
    reasons = []
    if not baseline.get("boundary_probe_attestation"):
        reasons.append("boundary_probe_attestation")
    if not baseline.get("severity_anchor_version"):
        reasons.append("severity_anchor_version")
    checklist = baseline.get("edge_input_checklist")
    if not checklist:
        reasons.append("edge_input_checklist")
    elif isinstance(checklist, dict) and \
            checklist.get("version") != CURRENT_EDGE_CHECKLIST:
        reasons.append("edge_input_checklist:version")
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
    intersection = base_keys & rerun_keys
    # Jaccard is auxiliary reporting only (NIN-927): it punishes
    # a rerun for extra findings exactly as hard as for misses,
    # which at small denominators fails a rerun that found every
    # baseline P0/P1 and raised adjudicable judgement extras.
    # The gate is baseline recall; extras are controlled by the
    # classification requirement plus precision/Jaccard/raw-count
    # disclosure, not by the overlap denominator.
    overlap_pct = (100.0 * len(intersection) / len(union)
                   if union else None)
    # Baseline with zero P0/P1 findings: recall is undefined
    # (0/0), never 100%. The gate fails closed below; whether
    # such a pair is acceptable is an adjudicator decision
    # outside the harness, not a vacuous pass.
    recall_pct = (100.0 * len(intersection) / len(base_keys)
                  if base_keys else None)
    precision_pct = (100.0 * len(intersection) / len(rerun_keys)
                     if rerun_keys else None)
    p0p1_counts = {
        "baseline": len(base_keys),
        "rerun": len(rerun_keys),
        "intersection": len(intersection),
        "union": len(union),
        "missed": len(base_keys - rerun_keys),
        "extra": len(rerun_keys - base_keys),
    }
    small_denominator = len(base_keys) < SMALL_DENOMINATOR_BELOW
    non_overlap = sorted(union - (base_keys & rerun_keys))
    normalised, unclassified, legacy_keys = \
        _normalise_classifications(
            classifications, non_overlap,
            rerun.get("severity_anchor_version"))
    # S1 disclosure: classification counts are prominent in the
    # report (false_positive extras especially) so a
    # recall-farming rerun is visible. Counts only; the gate
    # semantics are unchanged.
    classification_counts = {
        cls: sum(1 for v in normalised.values() if v == cls)
        for cls in CLASSIFICATIONS}
    classification_counts["unclassified"] = len(unclassified)
    extra_keys = rerun_keys - base_keys
    extra_classification_counts = {
        cls: sum(1 for k in extra_keys
                 if normalised.get(k) == cls)
        for cls in CLASSIFICATIONS}
    extra_classification_counts["unclassified"] = sum(
        1 for k in extra_keys if normalised.get(k) is None)
    baseline_legacy_reasons = _baseline_legacy_reasons(baseline)
    baseline_legacy = bool(baseline_legacy_reasons)
    baseline_anchor = baseline.get("severity_anchor_version")
    anchor_same = (baseline_anchor is None
                   or baseline_anchor
                   == rerun.get("severity_anchor_version"))
    score_diff = abs(float(baseline["score_100"])
                     - float(rerun["score_100"]))
    def _mutation_map(record):
        by_canonical, mapping = {}, {}
        for m in record.get("mutations", []):
            canonical = canonical_mutation_id(m["id"])
            by_canonical[canonical] = m["result"]
            if canonical != m["id"]:
                mapping[m["id"]] = canonical
        return by_canonical, mapping

    base_mut, base_mut_mapping = _mutation_map(baseline)
    rerun_mut, rerun_mut_mapping = _mutation_map(rerun)
    mutation_diff = {
        "only_baseline": sorted(set(base_mut) - set(rerun_mut)),
        "only_rerun": sorted(set(rerun_mut) - set(base_mut)),
        "result_changed": sorted(
            k for k in set(base_mut) & set(rerun_mut)
            if base_mut[k] != rerun_mut[k]),
    }
    mutation_id_canonicalisation = {
        "baseline": base_mut_mapping,
        "rerun": rerun_mut_mapping,
    }
    checks = {
        "operator_distinct": rerun["operator_id"] != seq2_operator,
        "baseline_operator_matches":
            baseline["operator_id"] == seq2_operator,
        "freeze_precedes_diff": frozen_at <= diff_at,
        "p0p1_baseline_recall_ge_80pct":
            recall_pct is not None
            and recall_pct >= BASELINE_RECALL_MIN_PCT,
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
        "p0p1_counts": p0p1_counts,
        "p0p1_baseline_recall_pct": (round(recall_pct, 2)
                                     if recall_pct is not None
                                     else None),
        "p0p1_baseline_recall_undefined": recall_pct is None,
        "p0p1_precision_pct": (round(precision_pct, 2)
                               if precision_pct is not None
                               else None),
        # Auxiliary only, not a gate check: disclosed so an
        # over-reporting rerun is visible, not auto-failed.
        "p0p1_overlap_pct_jaccard_auxiliary":
            (round(overlap_pct, 2)
             if overlap_pct is not None else None),
        "p0p1_small_denominator": small_denominator,
        "non_overlap": non_overlap,
        "classifications": normalised,
        "classification_counts": classification_counts,
        "extra_classification_counts":
            extra_classification_counts,
        "false_positive_extra_count":
            extra_classification_counts["false_positive"],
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
        "mutation_id_canonicalisation":
            mutation_id_canonicalisation,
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

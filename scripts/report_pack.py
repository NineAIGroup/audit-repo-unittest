#!/usr/bin/env python3
"""Scaffold, validate, and pack unittest-audit-report deliverables.

Default (split) structure: README.md entry page, mds/ for humans,
json/raw.json (full raw record, schema 1.0) and json/audit-summary.json
(auditor decision record, schema audit-summary/1.0, with a flat typed
dashboard object for ELK/table ingestion). On conflict, audit-summary
wins for decision numbers and raw wins for raw evidence. The legacy
single-file structure (mds/ + json/report.json) still validates and
packs for backward compatibility.

Subcommands:
  scaffold --out DIR [--force]
      Copy README + 13 md skeletons and the raw/audit-summary json
      skeletons into DIR. Skeletons fail validation until filled; that
      failure is the expected draft state.
  validate PATH [--summary FILE] [--md-dir DIR]
      PATH is a report directory (split or legacy, detected from json/)
      or a raw/report json file (legacy behaviour, plus optional
      --summary for split cross-checks and --md-dir for md checks).
      Checkpoint claims: a raw checkpoint may carry content_result,
      formal_result, and deviation beside the legacy result (result
      must equal formal_result). Deviation or content FAIL can never
      be formal PASS. In a report directory, any CP-A..CP-D formal
      PASS claim requires json/checkpoint-bundle.json, which is
      revalidated with checkpoint_gate.py against the report root
      and cross-checked gate by gate; a retrospective bundle
      computes formal FAIL, so the claim fails validation. Legacy
      reports whose checkpoints carry only result keep validating
      as legacy records, not as formal gate claims: a legacy
      result-only PASS is an unverified historical record with no
      evidence bundle behind it, and consumers must not treat it
      as a formal gate PASS. Only formal_result PASS backed by a
      revalidated bundle is a formal claim. The pristine unsealed
      checkpoint-bundle skeleton scaffold copies in does not change
      that (it is not a claim), while a formal claim against that
      skeleton fails with instructions to initialise a real bundle.
      Checks: required keys, enums, recomputed formulas (pass/kill
      rates, category weights/points/pct/status, suite quality, gate
      cap), dashboard flatness/types/consistency, cross raw/summary
      consistency, linkable toc, relative links and GitHub anchors,
      H1 per md file, absolute-path and raw-session bans. Malformed
      types produce errors, never crashes. Exit 1 lists every error.
  pack --md-dir SRC --json RAW [--summary SUMMARY] [--readme README]
       [--checkpoint-bundle BUNDLE] --out DIR [--force]
      Validate, then copy into the split structure (with --summary,
      --readme required) or the legacy report.json structure (without).
      The staged output must pass validate_report_dir before anything
      is moved into place, so pack never produces an invalid folder.
      Refuses to overwrite
      a non-empty output without --force; a forced re-pack removes
      stale md/json files.

Stdlib only. JSON Schemas in templates/report.schema.json (raw) and
templates/audit-summary.schema.json are the external contracts; this
validator enforces the named subset. Unknown fields are ignored by
consumers; the raw top level stays strict except optional revision.
"""
import argparse
import json
import math
import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import checkpoint_gate

SCRIPT_DIR = Path(__file__).resolve().parent
TOOLKIT_DIR = SCRIPT_DIR.parent
TEMPLATE_MD_DIR = TOOLKIT_DIR / "templates" / "unittest-audit-report" / "mds"
TEMPLATE_README = TOOLKIT_DIR / "templates" / "unittest-audit-report" / "README.md"
SKELETON_JSON = TOOLKIT_DIR / "templates" / "report-skeleton.json"
SUMMARY_SKELETON_JSON = TOOLKIT_DIR / "templates" / "audit-summary-skeleton.json"
CHECKPOINT_SKELETON_JSON = TOOLKIT_DIR / "templates" / "checkpoint-bundle-skeleton.json"
EXPECTED_MD_FILES = [
    "toc.md", "summaries.md", "verdict-and-baseline.md", "test-quality.md",
    "mutations.md", "findings.md", "owner-decisions.md", "suggestions.md",
    "history-and-diff.md", "inventory-summary.md", "process-and-skills.md",
    "report-json-schema.md", "evidence-and-limits.md",
]
REQUIRED_TOP_KEYS = {
    "schema_version", "generated_at", "repo", "audit_sequence", "snapshot_kind",
    "audit", "verdict", "metrics", "coverage", "test_quality", "mutations",
    "findings", "owner_decisions", "suggestions", "inventory_summary",
    "history", "pstack_skills", "openspec", "agent_communication",
    "checkpoints", "same_vendor_reviewer_caveat", "limits", "evidence_index",
}
CHECKPOINT_GATES = ("CP-A", "CP-B", "CP-C", "CP-D",
                    "CP-REPORT", "CP-DESIGN", "CP-DELIVERABLE")
VERDICT_LABELS = {"No tests", "Decorative", "Weak", "Useful with important gaps", "Strong"}
MUTATION_RESULTS = {"KILLED", "SURVIVED", "INFRA_ERROR", "TIMEOUT"}
MUTATION_PROTOTYPE_STATES = {"PROVEN_RED_GREEN", "NOT_APPLICABLE_KILLED", "ABSENT"}
SUGGESTION_PROTOTYPE_STATES = {"PROVEN", "GREEN_ONLY", "NONE"}
SNAPSHOT_KINDS = {"ORIGINAL", "REAUDIT_ORIGINAL", "ENHANCED_UNCOMMITTED_WORKTREE"}
HASH_RE = re.compile(r"^[0-9a-f]{40}$")
SESSION_REDACTED_RE = re.compile(r"^sha256:[0-9a-f]{12}$")
SESSION_RAW_RE = re.compile(r"^ses_[A-Za-z0-9]{15,}")
SESSION_RAW_ANYWHERE_RE = re.compile(r"ses_[A-Za-z0-9]{15,}")
ABS_PATH_RE = re.compile(
    r"(?:^|[\s\"'(=:])(/(?:Users|home|private|tmp|var|etc|opt|root|mnt|Volumes)/)"
    r"|(?:^|[\s\"'(=:])([A-Za-z]:\\)")
TOL = 0.06


MAX_NUM = 10 ** 15


def _is_num(x):
    """Finite, bounded number. Huge ints (10**400), inf and nan are
    malformed report values, not numbers to do arithmetic on: float()
    conversion and int/int division overflow on them."""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return False
    if isinstance(x, int):
        return abs(x) <= MAX_NUM
    return math.isfinite(x) and abs(x) <= MAX_NUM


def _is_count(x):
    return isinstance(x, int) and not isinstance(x, bool) and 0 <= x <= MAX_NUM


def _short(x):
    r = repr(x)
    return r if len(r) <= 60 else r[:57] + "..."


def _walk_strings(obj, trail=""):
    if isinstance(obj, str):
        yield trail, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from _walk_strings(v, trail + "/" + str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _walk_strings(v, trail + "/" + str(i))


def _close(errors, label, got, want):
    if not _is_num(got) or not _is_num(want) \
            or abs(float(got) - float(want)) > TOL:
        errors.append(f"{label}: got {_short(got)}, want {_short(want)} "
                      f"(tolerance {TOL})")


def _section(errors, data, key, kind):
    value = data.get(key)
    if not isinstance(value, kind):
        errors.append(f"{key} must be a JSON "
                      f"{'object' if kind is dict else 'array'}, "
                      f"got {type(value).__name__}")
        return kind()
    return value


def _check_counts(errors, label, obj, fields):
    for field in fields:
        value = obj.get(field)
        if value is not None and not _is_count(value):
            errors.append(f"{label}.{field} must be a non-negative "
                          f"integer or null, got {value!r}")


def validate_report(data):
    errors = []
    if not isinstance(data, dict):
        return ["top level must be a JSON object"]
    keys = set(data.keys())
    for missing in sorted(REQUIRED_TOP_KEYS - keys):
        errors.append(f"missing required top-level key: {missing}")
    # Optional revision object records a report-format revision of an
    # earlier deliverable. nin851_revision is its legacy alias, kept so
    # the original split deliverable still validates.
    for extra in sorted(keys - REQUIRED_TOP_KEYS - {"revision", "nin851_revision"}):
        errors.append(f"unexpected top-level key (schema 1.0 strict): {extra}")
    for rev_key in ("revision", "nin851_revision"):
        if rev_key in data and not isinstance(data[rev_key], dict):
            errors.append(f"{rev_key} must be a JSON object")
    if errors:
        return errors
    if data.get("schema_version") != "1.0":
        errors.append(f"schema_version must be '1.0', "
                      f"got {data.get('schema_version')!r}")
    repo = _section(errors, data, "repo", dict)
    commit = repo.get("commit")
    if not (isinstance(commit, str) and HASH_RE.match(commit)):
        errors.append(f"repo.commit must be a full 40-char hash, got {commit!r}")
    if data.get("snapshot_kind") not in SNAPSHOT_KINDS:
        errors.append(f"snapshot_kind must be one of {sorted(SNAPSHOT_KINDS)}, got {data.get('snapshot_kind')!r}")
    verdict = _section(errors, data, "verdict", dict)
    if verdict.get("label") not in VERDICT_LABELS:
        errors.append(f"verdict.label invalid: {verdict.get('label')!r}")
    if verdict.get("label_app_only") is not None and verdict.get("label_app_only") not in VERDICT_LABELS:
        errors.append(f"verdict.label_app_only invalid: {verdict.get('label_app_only')!r}")
    score = verdict.get("score_indicative")
    if not isinstance(score, dict):
        errors.append("verdict.score_indicative must be a JSON object")
        score = {}
    for side in ("overall", "app_only"):
        if score.get(side + "_is_official") is not False:
            errors.append(f"verdict.score_indicative.{side}_is_official must be false not official")
    metrics = _section(errors, data, "metrics", dict)
    _check_counts(errors, "metrics", metrics,
                  ("tests_total_defined", "tests_executed", "tests_passed",
                   "tests_failed", "tests_skipped"))
    passed, failed = metrics.get("tests_passed"), metrics.get("tests_failed")
    executed, defined = metrics.get("tests_executed"), metrics.get("tests_total_defined")
    if _is_num(passed) and _is_num(failed) and _is_num(executed) and executed != passed + failed:
        errors.append(f"metrics.tests_executed {executed} != passed+failed {passed + failed}")
    if _is_num(passed) and _is_num(executed) and executed:
        _close(errors, "metrics.pass_rate_pct", metrics.get("pass_rate_pct"), passed / executed * 100)
    if _is_num(passed) and _is_num(defined) and defined:
        _close(errors, "metrics.pass_rate_of_defined_pct", metrics.get("pass_rate_of_defined_pct"), passed / defined * 100)
    coverage = _section(errors, data, "coverage", dict)
    modules = coverage.get("modules")
    if not isinstance(modules, list):
        errors.append("coverage.modules must be a JSON array")
        modules = []
    for field in ("statements_total", "statements_missed"):
        if coverage.get(field) is not None and not _is_count(coverage[field]):
            errors.append(f"coverage.{field} must be a non-negative integer "
                          f"or null, got {_short(coverage[field])}")
    if coverage.get("coverage_pct") is not None \
            and not _is_num(coverage["coverage_pct"]):
        errors.append("coverage.coverage_pct must be a finite number or "
                      f"null, got {_short(coverage['coverage_pct'])}")
    module_sums = {"statements": 0, "missed": 0}
    for m in modules:
        if not isinstance(m, dict):
            errors.append("coverage.modules entries must be JSON objects")
            continue
        for field in ("statements", "missed"):
            value = m.get(field)
            if value is None:
                continue
            if not _is_count(value):
                errors.append(f"coverage.modules[{m.get('path')}].{field} "
                              f"must be a non-negative integer or null, "
                              f"got {_short(value)}")
            else:
                module_sums[field] += value
    for field, total_key in (("statements", "statements_total"),
                             ("missed", "statements_missed")):
        if _is_count(coverage.get(total_key)) \
                and module_sums[field] != coverage[total_key]:
            errors.append(f"coverage.modules {field} sum {module_sums[field]} "
                          f"!= {total_key} {coverage[total_key]}")
    mutations = _section(errors, data, "mutations", dict)
    _check_counts(errors, "mutations", mutations,
                  ("total_sampled", "killed", "survived", "infra_error",
                   "timeout"))
    results = mutations.get("results")
    if not isinstance(results, list):
        errors.append("mutations.results must be a JSON array")
        results = []
    for r in results:
        if not isinstance(r, dict):
            errors.append("mutations.results entries must be JSON objects")
            continue
        if r.get("result") not in MUTATION_RESULTS:
            errors.append(f"mutations.results {r.get('id')}: result invalid {r.get('result')!r}")
        if r.get("prototype_status") not in MUTATION_PROTOTYPE_STATES:
            errors.append(f"mutations.results {r.get('id')}: prototype_status invalid {r.get('prototype_status')!r}")
    killed = sum(1 for r in results if isinstance(r, dict) and r.get("result") == "KILLED")
    survived = sum(1 for r in results if isinstance(r, dict) and r.get("result") == "SURVIVED")
    if _is_num(mutations.get("killed")) and mutations["killed"] != killed:
        errors.append(f"mutations.killed {mutations['killed']} != results killed count {killed}")
    if _is_num(mutations.get("survived")) and mutations["survived"] != survived:
        errors.append(f"mutations.survived {mutations['survived']} != results survived count {survived}")
    denom = killed + survived
    if denom:
        _close(errors, "mutations.kill_rate_pct", mutations.get("kill_rate_pct"), killed / denom * 100)
    total_sampled = mutations.get("total_sampled")
    if _is_num(total_sampled) and total_sampled:
        _close(errors, "mutations.kill_rate_of_sampled_pct", mutations.get("kill_rate_of_sampled_pct"), killed / total_sampled * 100)
    if _is_num(total_sampled) and results and total_sampled != len(results):
        errors.append(f"mutations.total_sampled {total_sampled} != results count {len(results)}")
    for f in _section(errors, data, "findings", list):
        if not isinstance(f, dict):
            errors.append("findings entries must be JSON objects")
        elif not (isinstance(f.get("fixture_needed"), str) and f["fixture_needed"].strip()):
            errors.append(f"findings {f.get('id')}: fixture_needed must be a non-empty string")
        if isinstance(f, dict) and f.get("priority") is not None \
                and f.get("priority") not in ("P0", "P1", "P2"):
            errors.append(f"findings {f.get('id')}: priority invalid {f.get('priority')!r}")
    for s in _section(errors, data, "suggestions", list):
        if not isinstance(s, dict):
            errors.append("suggestions entries must be JSON objects")
        elif s.get("prototype_status") not in SUGGESTION_PROTOTYPE_STATES:
            errors.append(f"suggestions {s.get('title')!r}: prototype_status invalid {s.get('prototype_status')!r}")
    for h in _section(errors, data, "history", list):
        if not isinstance(h, dict):
            errors.append("history entries must be JSON objects")
            continue
        _check_counts(errors, f"history[{h.get('audit_sequence')}]", h,
                      ("tests_total_defined", "tests_executed",
                       "tests_passed", "tests_failed", "tests_skipped",
                       "mutations_total", "mutations_killed",
                       "mutations_survived"))
        for field in ("commit_app", "commit_tests"):
            value = h.get(field)
            if value is not None and not (isinstance(value, str)
                                          and HASH_RE.match(value)):
                errors.append(f"history[{h.get('audit_sequence')}].{field} "
                              f"must be a full 40-char hash or null, "
                              f"got {value!r}")
        for field in ("verdict_overall", "verdict_app_only"):
            if h.get(field) is not None and h.get(field) not in VERDICT_LABELS:
                errors.append(f"history[{h.get('audit_sequence')}].{field} "
                              f"invalid {h.get(field)!r}")
        if h.get("snapshot_kind") not in SNAPSHOT_KINDS:
            errors.append(f"history seq {h.get('audit_sequence')}: snapshot_kind invalid {h.get('snapshot_kind')!r}")
        hp, he, hd = h.get("tests_passed"), h.get("tests_executed"), h.get("tests_total_defined")
        if _is_num(hp) and _is_num(he) and he:
            _close(errors, f"history[{h.get('audit_sequence')}].pass_rate_pct", h.get("pass_rate_pct"), hp / he * 100)
        if _is_num(hp) and _is_num(hd) and hd:
            _close(errors, f"history[{h.get('audit_sequence')}].pass_rate_of_defined_pct", h.get("pass_rate_of_defined_pct"), hp / hd * 100)
        hk, hs = h.get("mutations_killed"), h.get("mutations_survived")
        if _is_num(hk) and _is_num(hs) and (hk + hs):
            _close(errors, f"history[{h.get('audit_sequence')}].kill_rate_pct", h.get("kill_rate_pct"), hk / (hk + hs) * 100)
        ht = h.get("mutations_total")
        if _is_num(hk) and _is_num(ht) and ht:
            _close(errors, f"history[{h.get('audit_sequence')}].kill_rate_of_sampled_pct", h.get("kill_rate_of_sampled_pct"), hk / ht * 100)
    checkpoint_entries = _section(errors, data, "checkpoints", list)
    seen_gates = []
    for c in checkpoint_entries:
        if not isinstance(c, dict):
            errors.append("checkpoints entries must be JSON objects")
            continue
        gate = c.get("gate")
        if gate not in CHECKPOINT_GATES:
            errors.append(f"checkpoints {gate!r}: gate invalid, "
                          f"want one of {list(CHECKPOINT_GATES)}")
        elif gate in seen_gates:
            errors.append(f"checkpoints {gate}: gate listed more "
                          "than once")
        else:
            seen_gates.append(gate)
        if c.get("result") not in ("PASS", "FAIL", "PENDING"):
            errors.append(f"checkpoints {c.get('gate')}: result invalid "
                          f"{c.get('result')!r}")
        for field in ("content_result", "formal_result"):
            if field in c and c[field] not in ("PASS", "FAIL",
                                               "PENDING"):
                errors.append(f"checkpoints {c.get('gate')}: "
                              f"{field} invalid {c[field]!r}")
        formal = c.get("formal_result", c.get("result"))
        if "formal_result" in c and c.get("result") != formal:
            errors.append(f"checkpoints {c.get('gate')}: result "
                          f"{c.get('result')!r} must equal "
                          f"formal_result {formal!r}")
        if formal == "PASS" and c.get("content_result") == "FAIL":
            errors.append(f"checkpoints {c.get('gate')}: content "
                          "FAIL cannot be formal PASS")
        if "deviation" in c and c["deviation"] is not None \
                and not isinstance(c["deviation"], str):
            errors.append(f"checkpoints {c.get('gate')}: deviation "
                          f"must be a string or null, "
                          f"got {c['deviation']!r}")
        if formal == "PASS" and c.get("deviation"):
            errors.append(f"checkpoints {c.get('gate')}: deviation "
                          "recorded, formal verdict cannot be PASS")
        sess = c.get("reviewer_session")
        if sess is None:
            if c.get("result") != "PENDING":
                errors.append(f"checkpoints {c.get('gate')}: reviewer_session null only allowed while PENDING")
        elif isinstance(sess, str) and SESSION_RAW_RE.match(sess):
            errors.append(f"checkpoints {c.get('gate')}: reviewer_session holds a raw session id, redact to sha256 short form")
        elif isinstance(sess, str) and SESSION_REDACTED_RE.match(sess):
            pass
        else:
            errors.append(f"checkpoints {c.get('gate')}: reviewer_session format invalid {sess!r}, want sha256 plus 12 hex or null while PENDING")
    # Formal fields opt a report into gate enforcement: once any
    # checkpoint carries content/formal/deviation, CP-A..CP-D must
    # each be claimed exactly once (duplicates already error
    # above), so a lone CP-A formal PASS cannot pass as complete.
    # Legacy result-only records make no formal claim and are not
    # completeness-checked; their PASS is unverified (see module
    # docstring).
    if any(isinstance(c, dict) and any(
            field in c for field in
            ("content_result", "formal_result", "deviation"))
            for c in checkpoint_entries):
        for gate in checkpoint_gate.GATES:
            if gate not in seen_gates:
                errors.append(f"checkpoints {gate}: missing; formal "
                              "checkpoint fields require CP-A..CP-D "
                              "exactly once")
    for trail, s in _walk_strings(data):
        if ABS_PATH_RE.search(s):
            errors.append(f"absolute local path at {trail}: {s[:60]}")
        if SESSION_RAW_ANYWHERE_RE.search(s):
            errors.append(f"raw session id at {trail}, redact to "
                          f"sha256 short form")
    return errors


SUMMARY_REQUIRED_TOP_KEYS = {
    "schema_version", "snapshot", "verdict", "score_derivation",
    "categories", "dashboard", "checks", "findings", "actions", "gate",
    "devops_sufficiency", "evidence_pointers", "trend",
}
CATEGORY_IDS = [
    "baseline_stability", "mutation_guarding", "coverage", "test_quality",
    "documentation_gate_honesty", "maintainability_warnings",
]
GATE_STATUSES = {"ready", "not_ready", "conditional"}
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
REF_DEF_RE = re.compile(r"^\s{0,3}\[([^\]]+)\]:\s*<?([^\s>]+)>?")
REF_USE_RE = re.compile(r"\[[^\]]*\]\[([^\]]*)\]")
HTML_LINK_RE = re.compile(r"""<(?:a|img)\b[^>]*\b(?:href|src)\s*=\s*["']([^"']+)["']""",
                          re.IGNORECASE)
DASHBOARD_REQUIRED_KEYS = (
    "gate_ready", "overall_score_100", "suite_quality_score_100",
    "gate_readiness_status", "verdict", "tests_passed", "tests_skipped",
    "coverage_pct", "mutations_killed", "mutations_sampled",
    "findings_p0", "findings_p1", "findings_p2",
    "categories_pass", "categories_warn", "categories_fail",
    "repo", "commit", "audit_sequence", "snapshot_kind", "schema_version",
)


def _dict_or_error(errors, data, key):
    value = data.get(key)
    if not isinstance(value, dict):
        errors.append(f"{key} must be a JSON object, got {type(value).__name__}")
        return {}
    return value


def _list_or_error(errors, data, key):
    value = data.get(key)
    if not isinstance(value, list):
        errors.append(f"{key} must be a JSON array, got {type(value).__name__}")
        return []
    return value


def validate_summary(data, raw=None):
    """Validate an audit-summary.json decision record.

    Errors are strings; malformed types never raise. When raw (the
    raw.json dict) is given, snapshot/verdict/headline numbers are
    cross-checked against it.
    """
    errors = []
    if not isinstance(data, dict):
        return ["summary top level must be a JSON object"]
    for missing in sorted(SUMMARY_REQUIRED_TOP_KEYS - set(data.keys())):
        errors.append(f"summary missing required top-level key: {missing}")
    if data.get("schema_version") != "audit-summary/1.0":
        errors.append("summary schema_version must be 'audit-summary/1.0', "
                      f"got {data.get('schema_version')!r}")
    snapshot = _dict_or_error(errors, data, "snapshot")
    verdict = _dict_or_error(errors, data, "verdict")
    _dict_or_error(errors, data, "score_derivation")
    dashboard = _dict_or_error(errors, data, "dashboard")
    checks = _dict_or_error(errors, data, "checks")
    findings = _list_or_error(errors, data, "findings")
    _list_or_error(errors, data, "actions")
    gate = _dict_or_error(errors, data, "gate")
    _dict_or_error(errors, data, "devops_sufficiency")
    _dict_or_error(errors, data, "evidence_pointers")
    _dict_or_error(errors, data, "trend")

    commit = snapshot.get("commit")
    if not (isinstance(commit, str) and HASH_RE.match(commit)):
        errors.append(f"snapshot.commit must be a full 40-char hash, got {commit!r}")
    if verdict.get("label") not in VERDICT_LABELS:
        errors.append(f"summary verdict.label invalid: {verdict.get('label')!r}")
    if verdict.get("label_app_only") is not None and verdict.get("label_app_only") not in VERDICT_LABELS:
        errors.append(f"summary verdict.label_app_only invalid: {verdict.get('label_app_only')!r}")
    gate_status = verdict.get("gate_readiness_status")
    if gate_status not in GATE_STATUSES:
        errors.append(f"verdict.gate_readiness_status must be one of {sorted(GATE_STATUSES)}, got {gate_status!r}")

    # Categories: six known ids, arithmetic recomputed.
    categories = _list_or_error(errors, data, "categories")
    by_id = {}
    for c in categories:
        if not isinstance(c, dict):
            errors.append("categories entries must be JSON objects")
            continue
        cid = c.get("id")
        if cid not in CATEGORY_IDS:
            errors.append(f"categories id unknown: {cid!r}")
            continue
        if cid in by_id:
            errors.append(f"categories id duplicated: {cid}")
        by_id[cid] = c
        weight, points = c.get("weight"), c.get("points")
        if not _is_num(weight) or weight <= 0:
            errors.append(f"categories[{cid}].weight must be a positive number, got {weight!r}")
            continue
        if not _is_num(points) or points < 0:
            errors.append(f"categories[{cid}].points must be a non-negative number, got {points!r}")
            continue
        if points > weight:
            errors.append(f"categories[{cid}].points {points} exceeds weight {weight}")
        pct = points / weight * 100
        _close(errors, f"categories[{cid}].pct", c.get("pct"), pct)
        want_status = "pass" if pct >= 80 else "warn" if pct >= 50 else "fail"
        if c.get("status") != want_status:
            errors.append(f"categories[{cid}].status got {c.get('status')!r}, want {want_status!r} for pct {pct:.1f}")
    for cid in CATEGORY_IDS:
        if cid not in by_id:
            errors.append(f"categories missing known id: {cid}")
    numeric = [c for c in by_id.values() if _is_num(c.get("weight")) and _is_num(c.get("points"))]
    if len(numeric) == len(CATEGORY_IDS):
        weight_sum = sum(c["weight"] for c in numeric)
        if abs(weight_sum - 100) > TOL:
            errors.append(f"categories weights sum {weight_sum} != 100")
        points_sum = sum(c["points"] for c in numeric)
        _close(errors, "verdict.overall_score_100 (category points sum)",
               verdict.get("overall_score_100"), points_sum)
        suite = [c for c in numeric if c["id"] != "documentation_gate_honesty"]
        if suite and verdict.get("suite_quality_score_100") is not None:
            suite_pct = sum(c["points"] for c in suite) / sum(c["weight"] for c in suite) * 100
            _close(errors, "verdict.suite_quality_score_100 (excluding documentation_gate_honesty)",
                   verdict.get("suite_quality_score_100"), suite_pct)

    # Gate cap: a P0 finding or a failed documentation/gate category
    # caps gate readiness at not_ready, whatever the score says.
    priorities = []
    for f in findings:
        if not isinstance(f, dict):
            errors.append("summary findings entries must be JSON objects")
            continue
        if f.get("priority") is not None and f.get("priority") not in ("P0", "P1", "P2"):
            errors.append(f"summary findings {f.get('id')}: priority invalid {f.get('priority')!r}")
        priorities.append(f.get("priority"))
    doc_cat = by_id.get("documentation_gate_honesty") or {}
    raw_priorities = []
    if isinstance(raw, dict) and isinstance(raw.get("findings"), list):
        raw_priorities = [f.get("priority") for f in raw["findings"]
                          if isinstance(f, dict)]
    capped = "P0" in priorities or "P0" in raw_priorities \
        or doc_cat.get("status") == "fail"
    if capped:
        if gate_status != "not_ready":
            errors.append("gate cap: P0 finding or documentation_gate_honesty fail "
                          f"requires gate_readiness_status not_ready, got {gate_status!r}")
        if dashboard.get("gate_ready") is not False:
            errors.append("gate cap: dashboard.gate_ready must be false when capped")

    # Dashboard: one flat ELK/table record, typed scalars only.
    for key, value in dashboard.items():
        if not isinstance(value, (str, int, float, bool)):
            errors.append(f"dashboard.{key} must be a flat scalar (str/int/float/bool), "
                          f"got {type(value).__name__}")
    for key, value in dashboard.items():
        if isinstance(value, (int, float)) and not isinstance(value, bool) \
                and not _is_num(value):
            errors.append(f"dashboard.{key} must be a finite bounded number, "
                          f"got {_short(value)}")
    for key in DASHBOARD_REQUIRED_KEYS:
        if key not in dashboard:
            errors.append(f"dashboard missing required core key: {key}")
    for key in ("overall_score_100", "tests_passed", "tests_skipped",
                "mutations_killed", "mutations_sampled",
                "findings_p0", "findings_p1", "findings_p2",
                "categories_pass", "categories_warn", "categories_fail",
                "audit_sequence", "warnings_per_run"):
        if key in dashboard and not _is_count(dashboard[key]):
            errors.append(f"dashboard.{key} must be a non-negative integer, "
                          f"got {_short(dashboard[key])}")
    for key in ("repo", "commit", "snapshot_kind", "schema_version",
                "verdict", "gate_readiness_status"):
        if key in dashboard and not (isinstance(dashboard[key], str)
                                     and dashboard[key].strip()):
            errors.append(f"dashboard.{key} must be a non-empty string, "
                          f"got {_short(dashboard[key])}")
    if dashboard.get("schema_version") not in (None, "audit-summary/1.0"):
        errors.append("dashboard.schema_version must be 'audit-summary/1.0', "
                      f"got {dashboard.get('schema_version')!r}")
    if "commit" in dashboard and isinstance(dashboard["commit"], str) \
            and not HASH_RE.match(dashboard["commit"]):
        errors.append("dashboard.commit must be a full 40-char hash, "
                      f"got {dashboard['commit']!r}")
    if dashboard.get("snapshot_kind") not in (None,) + tuple(SNAPSHOT_KINDS):
        errors.append(f"dashboard.snapshot_kind invalid: {dashboard.get('snapshot_kind')!r}")
    for dash_key, snap_key in (("repo", "repo"), ("commit", "commit"),
                               ("audit_sequence", "audit_sequence"),
                               ("snapshot_kind", "snapshot_kind")):
        if dash_key in dashboard and snapshot.get(snap_key) is not None \
                and dashboard[dash_key] != snapshot[snap_key]:
            errors.append(f"dashboard.{dash_key} {_short(dashboard[dash_key])} "
                          f"!= snapshot.{snap_key} {_short(snapshot[snap_key])}")
    if isinstance(dashboard.get("gate_ready"), bool) \
            and gate_status in GATE_STATUSES \
            and dashboard["gate_ready"] is not (gate_status == "ready"):
        errors.append(f"dashboard.gate_ready {dashboard['gate_ready']} "
                      f"inconsistent with gate_readiness_status {gate_status!r} "
                      "(gate_ready is true exactly when status is ready)")
    for prio in ("P0", "P1", "P2"):
        key = f"findings_{prio.lower()}"
        want = priorities.count(prio)
        if key in dashboard and dashboard[key] != want:
            errors.append(f"dashboard.{key} {_short(dashboard[key])} != "
                          f"summary findings {prio} count {want}")
    if "verdict_app_only" in dashboard \
            and verdict.get("label_app_only") is not None \
            and dashboard["verdict_app_only"] != verdict["label_app_only"]:
        errors.append(f"dashboard.verdict_app_only {dashboard['verdict_app_only']!r} "
                      f"!= verdict.label_app_only {verdict['label_app_only']!r}")
    for key in ("suite_quality_score_100", "coverage_pct"):
        if key in dashboard and not _is_num(dashboard[key]):
            errors.append(f"dashboard.{key} must be a number, got {dashboard[key]!r}")
    if "gate_ready" in dashboard and not isinstance(dashboard["gate_ready"], bool):
        errors.append(f"dashboard.gate_ready must be a boolean, got {dashboard['gate_ready']!r}")
    if _is_num(verdict.get("overall_score_100")) and "overall_score_100" in dashboard:
        _close(errors, "dashboard.overall_score_100", dashboard["overall_score_100"],
               verdict["overall_score_100"])
    if _is_num(verdict.get("suite_quality_score_100")) and "suite_quality_score_100" in dashboard:
        _close(errors, "dashboard.suite_quality_score_100", dashboard["suite_quality_score_100"],
               verdict["suite_quality_score_100"])
    if "gate_readiness_status" in dashboard and dashboard["gate_readiness_status"] != gate_status:
        errors.append("dashboard.gate_readiness_status "
                      f"{dashboard['gate_readiness_status']!r} != verdict {gate_status!r}")
    if "verdict" in dashboard and dashboard["verdict"] != verdict.get("label"):
        errors.append(f"dashboard.verdict {dashboard['verdict']!r} != verdict.label {verdict.get('label')!r}")
    for cid, c in by_id.items():
        key = f"score_{cid}_pct"
        if key in dashboard and _is_num(c.get("pct")):
            _close(errors, f"dashboard.{key}", dashboard[key], c["pct"])
    for status in ("pass", "warn", "fail"):
        key = f"categories_{status}"
        if key in dashboard:
            want = sum(1 for c in by_id.values() if c.get("status") == status)
            if dashboard[key] != want:
                errors.append(f"dashboard.{key} {dashboard[key]!r} != category count {want}")

    # Checks and gate rows are operational records, not prose.
    for group in ("passed", "failed", "not_checked"):
        rows = checks.get(group)
        if not isinstance(rows, list):
            errors.append(f"checks.{group} must be a JSON array")
            continue
        for row in rows:
            if not isinstance(row, dict):
                errors.append(f"checks.{group} entries must be objects with id and title")
                continue
            for field in ("id", "title"):
                if not (isinstance(row.get(field), str) and row[field].strip()):
                    errors.append(f"checks.{group} entry {field} must be a "
                                  f"non-empty string, got {_short(row.get(field))}")
            for field in ("category", "severity", "evidence", "priority"):
                if field in row and not isinstance(row[field], str):
                    errors.append(f"checks.{group} {row.get('id')}: {field} "
                                  f"must be a string, got {_short(row[field])}")
    gate_checks = gate.get("checks")
    if not isinstance(gate_checks, list) or not gate_checks:
        errors.append("gate.checks must be a non-empty JSON array")
    else:
        for row in gate_checks:
            if not isinstance(row, dict):
                errors.append("gate.checks entries must be JSON objects")
                continue
            for field in ("id", "check", "threshold", "frequency", "failure_action"):
                if not (isinstance(row.get(field), str) and row[field].strip()):
                    errors.append(f"gate.checks {row.get('id')}: {field} must "
                                  f"be a non-empty string, got {_short(row.get(field))}")

    # Cross-check against the raw record when available.
    if isinstance(raw, dict):
        raw_repo = raw.get("repo") if isinstance(raw.get("repo"), dict) else {}
        if snapshot.get("repo") != raw_repo.get("name"):
            errors.append(f"snapshot.repo {snapshot.get('repo')!r} != raw repo.name {raw_repo.get('name')!r}")
        if snapshot.get("commit") != raw_repo.get("commit"):
            errors.append("snapshot.commit != raw repo.commit")
        raw_verdict = raw.get("verdict") if isinstance(raw.get("verdict"), dict) else {}
        if verdict.get("label") != raw_verdict.get("label"):
            errors.append(f"summary verdict.label {verdict.get('label')!r} != raw verdict.label {raw_verdict.get('label')!r}")
        metrics = raw.get("metrics") if isinstance(raw.get("metrics"), dict) else {}
        for dash_key, raw_key in (("tests_passed", "tests_passed"),
                                  ("tests_skipped", "tests_skipped")):
            if dash_key in dashboard and dashboard[dash_key] != metrics.get(raw_key):
                errors.append(f"dashboard.{dash_key} {dashboard[dash_key]!r} != raw metrics.{raw_key} {metrics.get(raw_key)!r}")
        coverage = raw.get("coverage") if isinstance(raw.get("coverage"), dict) else {}
        if "coverage_pct" in dashboard and _is_num(coverage.get("coverage_pct")):
            _close(errors, "dashboard.coverage_pct (vs raw)", dashboard["coverage_pct"],
                   coverage["coverage_pct"])
        mutations = raw.get("mutations") if isinstance(raw.get("mutations"), dict) else {}
        for dash_key, raw_key in (("mutations_killed", "killed"),
                                  ("mutations_sampled", "total_sampled")):
            if dash_key in dashboard and dashboard[dash_key] != mutations.get(raw_key):
                errors.append(f"dashboard.{dash_key} {dashboard[dash_key]!r} != raw mutations.{raw_key} {mutations.get(raw_key)!r}")

        # Findings cannot be omitted to dodge the gate cap: summary
        # findings and dashboard counts must match the raw record.
        for prio in ("P0", "P1", "P2"):
            raw_count = raw_priorities.count(prio)
            if priorities.count(prio) != raw_count:
                errors.append(f"summary findings {prio} count "
                              f"{priorities.count(prio)} != raw findings "
                              f"{prio} count {raw_count}")
            key = f"findings_{prio.lower()}"
            if key in dashboard and dashboard[key] != raw_count:
                errors.append(f"dashboard.{key} {_short(dashboard[key])} != "
                              f"raw findings {prio} count {raw_count}")
        if verdict.get("label_app_only") != raw_verdict.get("label_app_only") \
                and not (verdict.get("label_app_only") is None
                         and raw_verdict.get("label_app_only") is None):
            if raw_verdict.get("label_app_only") is not None:
                errors.append(f"summary verdict.label_app_only "
                              f"{verdict.get('label_app_only')!r} != raw "
                              f"{raw_verdict.get('label_app_only')!r}")
        if "verdict_app_only" in dashboard \
                and raw_verdict.get("label_app_only") is not None \
                and dashboard["verdict_app_only"] != raw_verdict["label_app_only"]:
            errors.append(f"dashboard.verdict_app_only "
                          f"{dashboard['verdict_app_only']!r} != raw "
                          f"verdict.label_app_only {raw_verdict['label_app_only']!r}")
        for raw_key in ("warnings_per_run", "warnings"):
            if _is_num(metrics.get(raw_key)):
                if "warnings_per_run" in dashboard \
                        and dashboard["warnings_per_run"] != metrics[raw_key]:
                    errors.append(f"dashboard.warnings_per_run "
                                  f"{_short(dashboard['warnings_per_run'])} != "
                                  f"raw metrics.{raw_key} {_short(metrics[raw_key])}")
                break

    for trail, s in _walk_strings(data):
        if ABS_PATH_RE.search(s):
            errors.append(f"absolute local path in summary at {trail}: {s[:60]}")
        if SESSION_RAW_ANYWHERE_RE.search(s):
            errors.append(f"raw session id in summary at {trail}, redact to sha256 short form")
    return errors


def _github_anchor(heading):
    h = heading.strip().lower()
    h = re.sub(r"[^\w\- ]", "", h, flags=re.UNICODE)
    return h.replace(" ", "-")


def _md_headings_and_links(text):
    """Headings and link targets outside fenced code blocks.

    Inline links, reference-style links ([text][id], [id][], with
    [id]: target definitions) and HTML <a href>/<img src> targets are
    collected. Fences may be ``` or ~~~. Shortcut reference links
    ([id] alone) are not collected: they are indistinguishable from
    bracketed prose and checkboxes.
    """
    headings, links, fence = [], [], None
    ref_defs, ref_uses = {}, []
    for line in text.splitlines():
        stripped = line.strip()
        marker = stripped[:3] if stripped[:3] in ("```", "~~~") else None
        if marker and fence is None:
            fence = marker
            continue
        if marker and marker == fence:
            fence = None
            continue
        if fence:
            continue
        m = re.match(r"#{1,6}\s+(.*)", line)
        if m:
            headings.append(m.group(1))
        d = REF_DEF_RE.match(line)
        if d:
            ref_defs[d.group(1).strip().lower()] = d.group(2)
            continue
        links.extend(LINK_RE.findall(line))
        links.extend(HTML_LINK_RE.findall(line))
        for use in REF_USE_RE.findall(line):
            ref_uses.append(use)
        # Collapsed [id][]: label is the first bracket pair.
        for label in re.findall(r"\[([^\]]+)\]\[\]", line):
            ref_uses.append(label)
    for use in ref_uses:
        target = ref_defs.get(use.strip().lower())
        if target:
            links.append(target)
    return headings, links


def _anchors_for(text):
    anchors, seen = set(), {}
    for heading in _md_headings_and_links(text)[0]:
        base = _github_anchor(heading)
        count = seen.get(base, 0)
        seen[base] = count + 1
        anchors.add(base if count == 0 else f"{base}-{count}")
    return anchors


def _check_md_links(errors, md_files, report_root=None, legacy=False):
    """Relative links/anchors resolve; external links are skipped.

    Links to sibling md files always resolve-check. Links leaving the
    md dir (../README.md, ../json/*.json) resolve-check when a report
    root is known, and must stay inside it.
    """
    texts = {}
    for p in md_files:
        try:
            texts[p.resolve()] = p.read_text(errors="ignore")
        except OSError:
            texts[p.resolve()] = ""
    anchor_cache = {path: _anchors_for(text) for path, text in texts.items()}
    root = Path(report_root).resolve() if report_root else None
    for p in md_files:
        for target in _md_headings_and_links(texts[p.resolve()])[1]:
            target = target.strip().strip("<>").split()[0] if target.strip() else ""
            if not target or target.startswith(("http://", "https://", "mailto:", "tel:")):
                continue
            path_part, _, frag = target.partition("#")
            path_part = path_part.replace("%20", " ")
            dest = (p.parent / path_part).resolve() if path_part else p.resolve()
            leaves_md_dir = bool(path_part) and p.parent.resolve() not in dest.parents \
                and dest.parent != p.parent.resolve()
            if leaves_md_dir and root is None:
                continue
            if root is not None and root not in dest.parents and dest != root:
                errors.append(f"link escapes report root in {p.name}: {target}")
                continue
            if legacy and dest.name in ("README.md", "raw.json", "audit-summary.json"):
                continue  # split-only targets in md authored for v2
            if path_part and not dest.exists():
                errors.append(f"dead link in {p.name}: {target}")
                continue
            if frag and dest.suffix == ".md":
                if dest not in anchor_cache:
                    try:
                        anchor_cache[dest] = _anchors_for(dest.read_text(errors="ignore"))
                    except OSError:
                        anchor_cache[dest] = set()
                if frag not in anchor_cache[dest]:
                    errors.append(f"dead anchor in {p.name}: {target}")


def validate_md_dir(md_dir, legacy=False, report_root=None):
    """Validate the 13 md section files.

    Split mode (default): summaries/toc/README must carry the
    audit-summary json-wins sentence. Legacy mode accepts the old
    report.json sentence (or the split one, for md authored ahead of
    a legacy pack). Toc entries must be links, not plain text.
    """
    errors = []
    md_dir = Path(md_dir)
    if not md_dir.is_dir():
        return [f"md dir not found: {md_dir}"]
    texts = {}
    for name in EXPECTED_MD_FILES:
        p = md_dir / name
        if not p.is_file():
            errors.append(f"missing md file: {name}")
        elif p.stat().st_size == 0:
            errors.append(f"empty md file: {name}")
        else:
            texts[name] = p.read_text(errors="ignore")
            if not re.search(r"^#\s+\S", texts[name], re.M):
                errors.append(f"md file has no H1 heading: {name}")
    wins_texts = [texts.get("summaries.md", ""), texts.get("toc.md", "")]
    if report_root and (Path(report_root) / "README.md").is_file():
        wins_texts.append((Path(report_root) / "README.md").read_text(errors="ignore"))
    joined = "\n".join(wins_texts).lower()
    if legacy:
        if "report.json wins" not in joined and "audit-summary.json wins" not in joined \
                and "audit-summary.json` wins" not in joined:
            errors.append("summaries.md/toc.md must carry a json-wins sentence "
                          "naming report.json (legacy) or audit-summary.json")
    elif "audit-summary.json wins" not in joined and "audit-summary.json` wins" not in joined:
        errors.append("summaries.md/toc.md must carry the json-wins sentence "
                      "naming audit-summary.json")
    toc = texts.get("toc.md", "")
    if toc:
        toc_links = _md_headings_and_links(toc)[1]
        for name in EXPECTED_MD_FILES:
            if name == "toc.md":
                continue
            if not any(link.split("#")[0] == name for link in toc_links):
                errors.append(f"toc.md must link to {name} (linkable contents, not plain text)")
        stripped = LINK_RE.sub("", toc)
        stripped = REF_USE_RE.sub("", stripped)
        stripped = re.sub(r"(?m)^\s{0,3}\[[^\]]+\]:.*$", "", stripped)
        stripped = re.sub(r"<[^>]+>", "", stripped)
        if ".md" in stripped:
            errors.append("toc.md has plain-text .md entries outside links")
    md_files = [md_dir / name for name in EXPECTED_MD_FILES if name in texts]
    _check_md_links(errors, md_files, report_root=report_root, legacy=legacy)
    for name, text in texts.items():
        if ABS_PATH_RE.search(text):
            errors.append(f"absolute local path in {name}")
        if SESSION_RAW_ANYWHERE_RE.search(text):
            errors.append(f"raw session id in {name}, redact to sha256 short form")
    return errors


def _raw_checkpoint_entries(raw):
    """Dict checkpoint entries for CP-A..CP-D; malformed raw
    (non-object top level, non-array checkpoints) yields none,
    never a crash. Unknown gates are validate_report's error."""
    if isinstance(raw, dict) and isinstance(raw.get("checkpoints"),
                                            list):
        return [c for c in raw["checkpoints"]
                if isinstance(c, dict)
                and c.get("gate") in checkpoint_gate.GATES]
    return []


def _cross_check_bundle_claims(raw, bundle, computed):
    """Raw CP-A..CP-D claims vs bundle, gate by gate: formal
    verdict (recomputed), content_result, deviation, and
    reviewer_session must all agree with the bundle entry."""
    errors = []
    if not isinstance(bundle, dict):
        return errors  # validate_bundle already reported it
    bundle_entries = {}
    if isinstance(bundle.get("checkpoints"), list):
        bundle_entries = {c.get("gate"): c
                          for c in bundle["checkpoints"]
                          if isinstance(c, dict)}
    for c in _raw_checkpoint_entries(raw):
        gate = c["gate"]
        claimed = c.get("formal_result", c.get("result"))
        if claimed != computed.get(gate):
            errors.append(
                f"checkpoints {gate}: formal verdict claimed "
                f"{claimed!r} but bundle recomputes to "
                f"{computed.get(gate)!r}")
        entry = bundle_entries.get(gate)
        if entry is None:
            continue
        content = c.get("content_result")
        if content is not None \
                and content != entry.get("content_verdict"):
            errors.append(
                f"checkpoints {gate}: content_result {content!r} "
                f"!= bundle content verdict "
                f"{entry.get('content_verdict')!r}")
        if c.get("deviation") != entry.get("deviation"):
            errors.append(
                f"checkpoints {gate}: deviation "
                f"{c.get('deviation')!r} != bundle deviation "
                f"{entry.get('deviation')!r}")
        if c.get("reviewer_session") \
                != entry.get("reviewer_session"):
            errors.append(
                f"checkpoints {gate}: reviewer_session "
                f"{c.get('reviewer_session')!r} != bundle "
                f"reviewer_session "
                f"{entry.get('reviewer_session')!r}")
    return errors


def _is_scaffold_skeleton_bundle(bundle):
    """True only for the pristine unsealed skeleton scaffold()
    copies from templates/checkpoint-bundle-skeleton.json (empty
    ledger, placeholder author_session, every gate PENDING).

    Exact match on purpose: any edit at all -- a real audit_id, a
    stamped phase, an extra key -- makes it a real (possibly
    malformed or half-initialised) bundle, which is validated
    normally and never waved through as "not a claim".
    """
    return bundle == checkpoint_gate.skeleton_bundle(
        "sha256:000000000000", "example-audit")


def _checkpoint_bundle_errors(root, raw):
    """Cross-check raw checkpoint claims against the gate bundle.

    A formal PASS claim (formal_result PASS on CP-A..CP-D) needs
    json/checkpoint-bundle.json under the report root; the bundle
    is revalidated and its computed formal verdicts must match the
    raw claims. A bundle present without claims is still validated
    and cross-checked. Legacy result-only checkpoints make no
    formal claim and need no bundle, so the pristine unsealed
    skeleton scaffold() copies in is ignored for them (already-
    scaffolded legacy reports validate as written, no manual
    deletion); but checkpoints carrying content_result/
    formal_result against that skeleton are a formal claim with
    no evidence bundle and fail with instructions to initialise
    a real one.
    """
    errors = []
    entries = _raw_checkpoint_entries(raw)
    claims_pass = any(c.get("formal_result") == "PASS"
                      for c in entries)
    bundle_path = Path(root) / "json" / "checkpoint-bundle.json"
    if not bundle_path.is_file():
        if claims_pass:
            errors.append(
                "checkpoint formal PASS claimed but "
                "json/checkpoint-bundle.json is missing; a formal "
                "gate claim must validate against its evidence "
                "bundle")
        return errors
    try:
        bundle = _load_json(bundle_path)
    except (OSError, ValueError) as exc:
        return [f"cannot read json/checkpoint-bundle.json: {exc}"]
    if _is_scaffold_skeleton_bundle(bundle):
        if not any("content_result" in c or "formal_result" in c
                   for c in entries):
            return []  # legacy result-only: skeleton is no claim
        return [
            "json/checkpoint-bundle.json is still the unsealed "
            "scaffold skeleton (empty ledger, placeholder "
            "author_session), but the checkpoints carry "
            "content_result/formal_result formal claims; "
            "initialise a real bundle over it (checkpoint_gate.py "
            "init json/checkpoint-bundle.json --author-session "
            "sha256:<12 hex> --force) and record the gates, or "
            "remove the skeleton and the formal fields for a "
            "legacy result-only report"]
    bundle_errors, computed = checkpoint_gate.validate_bundle(
        bundle, Path(root))
    errors += [f"checkpoint bundle: {e}" for e in bundle_errors]
    errors += _cross_check_bundle_claims(raw, bundle, computed)
    return errors


def validate_report_dir(report_dir):
    """Validate a whole deliverable folder, split or legacy."""
    root = Path(report_dir)
    if not root.is_dir():
        return [f"report dir not found: {root}"]
    errors = []
    raw_path = root / "json" / "raw.json"
    summary_path = root / "json" / "audit-summary.json"
    legacy_path = root / "json" / "report.json"
    split = raw_path.is_file() or summary_path.is_file()
    if split and legacy_path.is_file():
        errors.append("both split json (raw/audit-summary) and legacy json/report.json "
                      "present; remove the stale legacy file")
    raw = summary = None
    if split:
        readme = root / "README.md"
        if not readme.is_file() or readme.stat().st_size == 0:
            errors.append("missing or empty README.md entry page")
        else:
            text = readme.read_text(errors="ignore")
            if not re.search(r"^#\s+\S", text, re.M):
                errors.append("README.md has no H1 heading")
            if ABS_PATH_RE.search(text):
                errors.append("absolute local path in README.md")
            if SESSION_RAW_ANYWHERE_RE.search(text):
                errors.append("raw session id in README.md, redact to sha256 short form")
            _check_md_links(errors, [readme], report_root=root)
        for label, path in (("json/raw.json", raw_path),
                            ("json/audit-summary.json", summary_path)):
            if not path.is_file():
                errors.append(f"missing {label}")
        if raw_path.is_file():
            try:
                raw = _load_json(raw_path)
                errors += validate_report(raw)
            except (OSError, ValueError) as exc:
                errors.append(f"cannot read json/raw.json: {exc}")
        if summary_path.is_file():
            try:
                summary = _load_json(summary_path)
                errors += validate_summary(summary, raw=raw)
            except (OSError, ValueError) as exc:
                errors.append(f"cannot read json/audit-summary.json: {exc}")
        errors += validate_md_dir(root / "mds", legacy=False, report_root=root)
        errors += _checkpoint_bundle_errors(root, raw)
    elif legacy_path.is_file():
        try:
            raw = _load_json(legacy_path)
            errors += validate_report(raw)
        except (OSError, ValueError) as exc:
            errors.append(f"cannot read json/report.json: {exc}")
        errors += validate_md_dir(root / "mds", legacy=True, report_root=root)
        errors += _checkpoint_bundle_errors(root, raw)
    else:
        errors.append("no json/raw.json + json/audit-summary.json (split) "
                      "or json/report.json (legacy) under report dir")
        errors += validate_md_dir(root / "mds", legacy=True, report_root=root)
    return errors


def _refuse_nonempty(out, force, label):
    out = Path(out)
    if out.exists() and not out.is_dir():
        return [f"{label} output exists and is not a directory: {out}"]
    if out.exists() and any(out.iterdir()) and not force:
        return [f"{label} output exists and is non-empty; pass --force to overwrite: {out}"]
    return []


def _copy_unless_same(src, dst):
    if Path(src).resolve() != Path(dst).resolve():
        shutil.copyfile(src, dst)


def _clean_stale(out, keep_json, keep_readme):
    """Force re-pack/scaffold: no stale md/json/README left behind."""
    mds, json_dir = out / "mds", out / "json"
    if mds.is_dir():
        for stale in mds.glob("*.md"):
            if stale.name not in EXPECTED_MD_FILES:
                stale.unlink()
    if json_dir.is_dir():
        for stale in json_dir.glob("*.json"):
            if stale.name not in keep_json:
                stale.unlink()
    readme = out / "README.md"
    if not keep_readme and readme.is_file():
        readme.unlink()


def scaffold(out, force=False):
    errors = _refuse_nonempty(out, force, "scaffold")
    if errors:
        return errors
    out = Path(out)
    (out / "mds").mkdir(parents=True, exist_ok=True)
    (out / "json").mkdir(parents=True, exist_ok=True)
    if force:
        _clean_stale(out, {"raw.json", "audit-summary.json",
                           "checkpoint-bundle.json"}, keep_readme=True)
    _copy_unless_same(TEMPLATE_README, out / "README.md")
    for name in EXPECTED_MD_FILES:
        _copy_unless_same(TEMPLATE_MD_DIR / name, out / "mds" / name)
    _copy_unless_same(SKELETON_JSON, out / "json" / "raw.json")
    _copy_unless_same(SUMMARY_SKELETON_JSON, out / "json" / "audit-summary.json")
    if CHECKPOINT_SKELETON_JSON.is_file():
        _copy_unless_same(CHECKPOINT_SKELETON_JSON,
                          out / "json" / "checkpoint-bundle.json")
    return []


def _normalise_evidence_rel(rel):
    """Normalised posix evidence path, or None when unsafe:
    non-string, empty, absolute, backslash, or traversal."""
    if not isinstance(rel, str) or not rel.strip() \
            or "\\" in rel or Path(rel).is_absolute():
        return None
    parts = [p for p in Path(rel).parts if p != "."]
    if not parts or ".." in parts:
        return None
    return "/".join(parts)


def _bundle_evidence_paths(bundle_data):
    """(normalised evidence paths, errors) from a bundle object.
    Malformed types produce errors, never crashes."""
    paths, errors = [], []
    if not isinstance(bundle_data, dict):
        return paths, ["checkpoint bundle top level must be a "
                       "JSON object"]
    entries = bundle_data.get("checkpoints")
    if not isinstance(entries, list):
        return paths, ["checkpoint bundle checkpoints must be a "
                       "JSON array"]
    for entry in entries:
        if not isinstance(entry, dict):
            errors.append("checkpoint bundle checkpoints entries "
                          "must be JSON objects")
            continue
        evidence = entry.get("evidence")
        if evidence is None:
            continue
        if not isinstance(evidence, list):
            errors.append(f"checkpoint bundle {entry.get('gate')}: "
                          "evidence must be a JSON array")
            continue
        for ev in evidence:
            if not isinstance(ev, dict):
                errors.append(
                    f"checkpoint bundle {entry.get('gate')}: "
                    "evidence entries must be JSON objects")
                continue
            rel = _normalise_evidence_rel(ev.get("path"))
            if rel is None:
                errors.append(
                    f"checkpoint bundle {entry.get('gate')}: "
                    f"evidence path must be relative and stay "
                    f"inside the report root: {ev.get('path')!r}")
            else:
                paths.append(rel)
    return paths, errors


def pack(md_dir, json_file, out, force=False, summary_file=None, readme_file=None, checkpoint_bundle=None, checkpoint_evidence_root=None):
    """Pack split (with summary) or legacy (without) deliverable.

    Split pack requires --readme. Output is staged in a temp folder
    and must pass validate_report_dir (links resolve against the
    output root, README present, cross-checks hold) before anything
    is moved into place; a failed pack leaves the output untouched.
    """
    errors = _refuse_nonempty(out, force, "pack")
    if summary_file and not readme_file:
        errors.append("split pack requires --readme (README.md entry page); "
                      "without it the packed folder would fail validation")
    if checkpoint_bundle \
            and not Path(checkpoint_bundle).is_file():
        errors.append(f"checkpoint bundle not found: "
                      f"{checkpoint_bundle}")
    try:
        data = json.loads(Path(json_file).read_text())
    except (OSError, ValueError) as exc:
        return errors + [f"cannot read json: {exc}"]
    errors += validate_report(data)
    if summary_file:
        try:
            summary = json.loads(Path(summary_file).read_text())
            errors += validate_summary(summary, raw=data)
        except (OSError, ValueError) as exc:
            errors.append(f"cannot read summary json: {exc}")
    errors += validate_md_dir(md_dir, legacy=not summary_file)
    if readme_file:
        readme = Path(readme_file)
        if not readme.is_file():
            errors.append(f"readme not found: {readme}")
        else:
            text = readme.read_text(errors="ignore")
            if not re.search(r"^#\s+\S", text, re.M):
                errors.append("readme has no H1 heading")
            if ABS_PATH_RE.search(text):
                errors.append("absolute local path in readme")
            if SESSION_RAW_ANYWHERE_RE.search(text):
                errors.append("raw session id in readme, redact to sha256 short form")
    if errors:
        return errors
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    staged = Path(tempfile.mkdtemp(prefix=".report-pack-", dir=out.parent))
    try:
        (staged / "mds").mkdir()
        (staged / "json").mkdir()
        for name in EXPECTED_MD_FILES:
            shutil.copyfile(Path(md_dir) / name, staged / "mds" / name)
        if summary_file:
            shutil.copyfile(json_file, staged / "json" / "raw.json")
            shutil.copyfile(summary_file, staged / "json" / "audit-summary.json")
        else:
            shutil.copyfile(json_file, staged / "json" / "report.json")
        if readme_file:
            shutil.copyfile(readme_file, staged / "README.md")
        if checkpoint_bundle:
            shutil.copyfile(checkpoint_bundle,
                            staged / "json" / "checkpoint-bundle.json")
            # Evidence files travel with the bundle so the packed
            # report is self-verifying: copy each listed file from
            # the evidence root to the same relative path under
            # the report root. Default evidence root mirrors
            # file-mode validate: a bundle sitting in json/
            # resolves evidence against the report root above it,
            # otherwise against the bundle's directory.
            if checkpoint_evidence_root:
                ev_root = Path(checkpoint_evidence_root)
            else:
                ev_root = Path(checkpoint_bundle).resolve().parent
                if ev_root.name == "json":
                    ev_root = ev_root.parent
            try:
                bundle_data = _load_json(checkpoint_bundle)
            except (OSError, ValueError) as exc:
                return [f"cannot read checkpoint bundle: {exc}"]
            rel_paths, ev_errors = _bundle_evidence_paths(
                bundle_data)
            # Evidence must never overwrite a staged deliverable
            # file (json/raw.json, README.md, mds/*.md, the bundle
            # itself, ...), its parent directories, or another
            # evidence file. Case-folded comparison also refuses
            # collisions on case-insensitive filesystems.
            protected = {p.relative_to(staged).as_posix().casefold()
                         for p in staged.rglob("*") if p.is_file()}
            seen_evidence = set()
            copies = []
            for rel in rel_paths:
                folded = rel.casefold()
                if folded in seen_evidence:
                    ev_errors.append(
                        f"checkpoint evidence path listed more "
                        f"than once: {rel}")
                    continue
                seen_evidence.add(folded)
                if any(folded == keep
                       or folded.startswith(keep + "/")
                       or keep.startswith(folded + "/")
                       for keep in protected):
                    ev_errors.append(
                        f"checkpoint evidence path collides with "
                        f"a deliverable file, refusing to "
                        f"overwrite: {rel}")
                    continue
                src_ev = ev_root / rel
                if not src_ev.is_file():
                    ev_errors.append(
                        f"checkpoint evidence file missing: {rel} "
                        f"(under evidence root {ev_root})")
                    continue
                # A symlinked source (or symlinked parent) must
                # still resolve inside the evidence root; copying
                # outside files into the deliverable is refused.
                if ev_root.resolve() not in \
                        src_ev.resolve().parents:
                    ev_errors.append(
                        f"checkpoint evidence file resolves "
                        f"outside the evidence root, refusing to "
                        f"copy: {rel}")
                    continue
                copies.append((src_ev, rel))
            if ev_errors:
                return ev_errors
            for src_ev, rel in copies:
                dst_ev = staged / rel
                dst_ev.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src_ev, dst_ev)
        staged_errors = validate_report_dir(staged)
        if staged_errors:
            return [f"pack would produce an invalid report: {e}"
                    for e in staged_errors]
        (out / "mds").mkdir(parents=True, exist_ok=True)
        (out / "json").mkdir(parents=True, exist_ok=True)
        if force:
            keep = {"raw.json", "audit-summary.json"} if summary_file else {"report.json"}
            if checkpoint_bundle:
                keep.add("checkpoint-bundle.json")
            # Evidence listed by a previous bundle in the output
            # is stale once re-packed without it (or with a bundle
            # listing different evidence): remove those files too,
            # not just the stale bundle json. Deliverable paths
            # and files in the new staged pack are never removed.
            stale_evidence = []
            old_bundle = out / "json" / "checkpoint-bundle.json"
            if old_bundle.is_file():
                try:
                    stale_evidence, _ = _bundle_evidence_paths(
                        _load_json(old_bundle))
                except (OSError, ValueError):
                    stale_evidence = []
            _clean_stale(out, keep, keep_readme=bool(readme_file))
            staged_rels = {p.relative_to(staged).as_posix()
                           .casefold()
                           for p in staged.rglob("*") if p.is_file()}
            for rel in stale_evidence:
                if rel.casefold() in staged_rels:
                    continue
                target = out / rel
                if target.is_file() or target.is_symlink():
                    target.unlink()
                    parent = target.parent
                    while parent != out and parent.is_dir() \
                            and not any(parent.iterdir()):
                        parent.rmdir()
                        parent = parent.parent
        for src in sorted(staged.rglob("*")):
            if src.is_file():
                _copy_unless_same(src, out / src.relative_to(staged))
        return []
    finally:
        shutil.rmtree(staged, ignore_errors=True)


def _load_json(path):
    return json.loads(Path(path).read_text())


def _print_tool_identity(bundle_path, bundle_root):
    """Print validator + bundle tool identity and identity
    warnings for a validate run (A7). Missing/unreadable bundle
    prints the validator identity only; the validation errors
    themselves are reported by the caller as before."""
    print(checkpoint_gate.format_tool_identity(
        checkpoint_gate.tool_identity(), label="validator tool"))
    bundle_path = Path(bundle_path)
    if not bundle_path.is_file():
        print("bundle tool: no checkpoint bundle present")
        return
    try:
        bundle = _load_json(bundle_path)
    except (OSError, ValueError):
        print("bundle tool: checkpoint bundle unreadable")
        return
    print(checkpoint_gate.format_tool_identity(
        bundle.get("tool") if isinstance(bundle, dict) else None,
        label="bundle tool",
        legacy=isinstance(bundle, dict) and "tool" not in bundle))
    _errors, _computed, warnings = \
        checkpoint_gate.validate_bundle_detailed(
            bundle, Path(bundle_root))
    for w in warnings:
        print("WARNING:", w)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Scaffold, validate, and pack unittest-audit-report deliverables.")
    sub = parser.add_subparsers(dest="command", required=True)
    p_scaffold = sub.add_parser("scaffold")
    p_scaffold.add_argument("--out", required=True)
    p_scaffold.add_argument("--force", action="store_true")
    p_validate = sub.add_parser("validate")
    p_validate.add_argument("path", help="report directory, or raw/report json file")
    p_validate.add_argument("--summary", default=None, help="audit-summary.json (file mode)")
    p_validate.add_argument("--md-dir", default=None)
    p_validate.add_argument("--checkpoint-bundle", default=None,
                            help="gate evidence bundle (json file mode); "
                                 "evidence paths resolve against its "
                                 "parent directory's parent when it "
                                 "sits in json/, else its directory")
    p_pack = sub.add_parser("pack")
    p_pack.add_argument("--md-dir", required=True)
    p_pack.add_argument("--json", required=True, dest="json_file", help="raw.json (split) or report.json (legacy)")
    p_pack.add_argument("--summary", default=None, help="audit-summary.json; presence selects split structure")
    p_pack.add_argument("--readme", default=None)
    p_pack.add_argument("--checkpoint-evidence-root", default=None,
                        help="directory bundle evidence paths resolve "
                             "against when packing (default: the "
                             "bundle's parent directory's parent "
                             "when it sits in json/, else its "
                             "directory)")
    p_pack.add_argument("--checkpoint-bundle", default=None,
                        help="gate evidence bundle to copy into "
                             "json/checkpoint-bundle.json; evidence "
                             "paths resolve against the packed "
                             "report root")
    p_pack.add_argument("--out", required=True)
    p_pack.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "scaffold":
        errors = scaffold(args.out, args.force)
        if errors:
            for e in errors: print("ERROR:", e)
            return 1
        print(f"scaffolded {args.out}: README.md, {len(EXPECTED_MD_FILES)} md files, "
              "json/raw.json + json/audit-summary.json skeletons "
              "(draft, fails validation until completed)")
        return 0
    if args.command == "validate":
        path = Path(args.path)
        if path.is_dir():
            if args.summary or args.md_dir or args.checkpoint_bundle:
                print("ERROR: --summary/--md-dir/--checkpoint-bundle apply to json file mode, not a report directory")
                return 1
            _print_tool_identity(
                path / "json" / "checkpoint-bundle.json", path)
            errors = validate_report_dir(path)
            if errors:
                for e in errors: print("ERROR:", e)
                return 1
            print(f"VALID: report directory {path}")
            return 0
        try:
            data = _load_json(path)
        except (OSError, ValueError) as exc:
            print(f"ERROR: cannot read json: {exc}")
            return 1
        errors = validate_report(data)
        if args.summary:
            try:
                summary = _load_json(args.summary)
                errors += validate_summary(summary, raw=data)
            except (OSError, ValueError) as exc:
                errors.append(f"cannot read summary json: {exc}")
        if args.checkpoint_bundle:
            bundle_path = Path(args.checkpoint_bundle)
            bundle_root = bundle_path.resolve().parent
            if bundle_root.name == "json":
                bundle_root = bundle_root.parent
            _print_tool_identity(bundle_path, bundle_root)
            try:
                bundle = _load_json(bundle_path)
                b_errors, computed = checkpoint_gate.validate_bundle(
                    bundle, bundle_root)
                errors += [f"checkpoint bundle: {e}"
                           for e in b_errors]
                errors += _cross_check_bundle_claims(
                    data, bundle, computed)
            except (OSError, ValueError) as exc:
                errors.append(f"cannot read checkpoint bundle: {exc}")
        elif any(c.get("formal_result") == "PASS"
                 for c in _raw_checkpoint_entries(data)):
            print(checkpoint_gate.format_tool_identity(
                checkpoint_gate.tool_identity(),
                label="validator tool"))
            print("bundle tool: no checkpoint bundle given")
            errors.append("checkpoint formal PASS claimed but no "
                          "--checkpoint-bundle given; a formal gate "
                          "claim must validate against its evidence "
                          "bundle")
        else:
            print(checkpoint_gate.format_tool_identity(
                checkpoint_gate.tool_identity(),
                label="validator tool"))
            print("bundle tool: no checkpoint bundle given")
        if args.md_dir:
            root = Path(args.md_dir).resolve().parent
            known_root = root if (root / "json").is_dir() or (root / "README.md").is_file() else None
            errors += validate_md_dir(args.md_dir, legacy=not args.summary,
                                      report_root=known_root)
        if errors:
            for e in errors: print("ERROR:", e)
            return 1
        m = data.get("metrics") or {}
        print(f"VALID: {m.get('tests_passed')} passed, {m.get('tests_skipped')} skipped, coverage {data.get('coverage', {}).get('coverage_pct')}, mutations killed {data.get('mutations', {}).get('killed')} of {data.get('mutations', {}).get('total_sampled')}"
              + ("; audit-summary cross-checked" if args.summary else ""))
        return 0
    errors = pack(args.md_dir, args.json_file, args.out, args.force,
                  summary_file=args.summary, readme_file=args.readme,
                  checkpoint_bundle=args.checkpoint_bundle,
                  checkpoint_evidence_root=
                  args.checkpoint_evidence_root)
    if errors:
        for e in errors: print("ERROR:", e)
        return 1
    kind = "json/raw.json + json/audit-summary.json" if args.summary else "json/report.json (legacy)"
    print(f"packed {args.out}: {len(EXPECTED_MD_FILES)} md files plus {kind}")
    return 0



def _warn_direct_invocation():
    """Warn when run directly instead of through auditctl (NIN-904).

    Direct execution bypasses auditctl preflight; it is not a
    security boundary (the env marker is spoofable), but the
    bypass must never be silent. auditctl sets AUDITCTL_WRAPPED=1
    for wrapped commands; importing this module never warns.
    """
    import os
    if os.environ.get("AUDITCTL_WRAPPED") != "1":
        print("WARNING: direct invocation bypasses auditctl "
              "preflight; use scripts/auditctl.py (see "
              "docs/auditctl-contract.md)", file=sys.stderr)


if __name__ == "__main__":
    _warn_direct_invocation()
    sys.exit(main())

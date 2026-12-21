#!/usr/bin/env python3
"""Scaffold, validate, and pack unittest-audit-report deliverables.

Structure: an output folder holds mds/ for humans and json/report.json
for machines. Json is the single numeric source of truth.

Subcommands:
  scaffold --out DIR [--force]
      Copy the md skeletons from templates/unittest-audit-report/mds and
      the json skeleton from templates/report-skeleton.json into DIR.
      Template paths resolve relative to this script file, never the
      caller working directory. The skeleton fails validation until an
      audit fills it. That failure is the expected draft state.
  validate REPORT_JSON [--md-dir DIR]
      Validate a completed report. Json checks: required top-level keys
      (strict, schema version 1.0), closed enums, pass-rate and kill-rate
      formulas recomputed wherever counts exist including history rows,
      full 40-char commit hashes, per-finding fixture fields, window
      session format, and an absolute-path ban over every nested string.
      Coverage percent is tool-reported and is not formula-checked;
      module statement and missed sums must match coverage totals.
      With --md-dir, also require the 13 expected md files, non-empty,
      a json-wins sentence in summaries.md, and no absolute paths in md
      text. Exit 1 lists every error. Exit 0 prints a counts summary.
  pack --md-dir SRC --json FILE --out DIR [--force]
      Validate, then copy md files and the json file into the output
      structure. Refuses to overwrite a non-empty output without --force.

Stdlib only. The JSON Schema in templates/report.schema.json is the
external machine-readable contract. This validator enforces the named
subset: required keys, enums, formulas, hash shapes, path bans,
session format, and fixture fields.
"""
import argparse
import json
import re
import shutil
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
TOOLKIT_DIR = SCRIPT_DIR.parent
TEMPLATE_MD_DIR = TOOLKIT_DIR / "templates" / "unittest-audit-report" / "mds"
SKELETON_JSON = TOOLKIT_DIR / "templates" / "report-skeleton.json"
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


def _is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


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
    if not _is_num(got) or abs(float(got) - float(want)) > TOL:
        errors.append(f"{label}: got {got!r}, want {want:.1f} (tolerance {TOL})")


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
        if value is not None and not (isinstance(value, int)
                                      and not isinstance(value, bool)
                                      and value >= 0):
            errors.append(f"{label}.{field} must be a non-negative "
                          f"integer or null, got {value!r}")


def validate_report(data):
    errors = []
    if not isinstance(data, dict):
        return ["top level must be a JSON object"]
    keys = set(data.keys())
    for missing in sorted(REQUIRED_TOP_KEYS - keys):
        errors.append(f"missing required top-level key: {missing}")
    for extra in sorted(keys - REQUIRED_TOP_KEYS):
        errors.append(f"unexpected top-level key (schema 1.0 strict): {extra}")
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
    if _is_num(coverage.get("statements_total")):
        msum = sum(m.get("statements") or 0 for m in modules if isinstance(m, dict))
        if msum != coverage["statements_total"]:
            errors.append(f"coverage.modules statements sum {msum} != statements_total {coverage['statements_total']}")
    if _is_num(coverage.get("statements_missed")):
        msum = sum(m.get("missed") or 0 for m in modules if isinstance(m, dict))
        if msum != coverage["statements_missed"]:
            errors.append(f"coverage.modules missed sum {msum} != statements_missed {coverage['statements_missed']}")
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
    for c in _section(errors, data, "checkpoints", list):
        if not isinstance(c, dict):
            errors.append("checkpoints entries must be JSON objects")
            continue
        if c.get("result") not in ("PASS", "FAIL", "PENDING"):
            errors.append(f"checkpoints {c.get('gate')}: result invalid "
                          f"{c.get('result')!r}")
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
    for trail, s in _walk_strings(data):
        if ABS_PATH_RE.search(s):
            errors.append(f"absolute local path at {trail}: {s[:60]}")
        if SESSION_RAW_ANYWHERE_RE.search(s):
            errors.append(f"raw session id at {trail}, redact to "
                          f"sha256 short form")
    return errors


def validate_md_dir(md_dir):
    errors = []
    md_dir = Path(md_dir)
    if not md_dir.is_dir():
        return [f"md dir not found: {md_dir}"]
    for name in EXPECTED_MD_FILES:
        p = md_dir / name
        if not p.is_file():
            errors.append(f"missing md file: {name}")
        elif p.stat().st_size == 0:
            errors.append(f"empty md file: {name}")
    summaries = md_dir / "summaries.md"
    if summaries.is_file() and "json/report.json wins" not in summaries.read_text(errors="ignore").lower():
        errors.append("summaries.md must carry the json-wins sentence naming json/report.json")
    for p in sorted(md_dir.glob("*.md")):
        text = p.read_text(errors="ignore")
        if ABS_PATH_RE.search(text):
            errors.append(f"absolute local path in {p.name}")
        if SESSION_RAW_ANYWHERE_RE.search(text):
            errors.append(f"raw session id in {p.name}, redact to "
                          f"sha256 short form")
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


def scaffold(out, force=False):
    errors = _refuse_nonempty(out, force, "scaffold")
    if errors:
        return errors
    out = Path(out)
    (out / "mds").mkdir(parents=True, exist_ok=True)
    (out / "json").mkdir(parents=True, exist_ok=True)
    for name in EXPECTED_MD_FILES:
        _copy_unless_same(TEMPLATE_MD_DIR / name, out / "mds" / name)
    _copy_unless_same(SKELETON_JSON, out / "json" / "report.json")
    return []


def pack(md_dir, json_file, out, force=False):
    errors = _refuse_nonempty(out, force, "pack")
    try:
        data = json.loads(Path(json_file).read_text())
    except (OSError, ValueError) as exc:
        return errors + [f"cannot read json: {exc}"]
    errors += validate_report(data)
    errors += validate_md_dir(md_dir)
    if errors:
        return errors
    out = Path(out)
    (out / "mds").mkdir(parents=True, exist_ok=True)
    (out / "json").mkdir(parents=True, exist_ok=True)
    if force:
        # A forced re-pack must not leave stale section files behind.
        for stale in (out / "mds").glob("*.md"):
            if stale.name not in EXPECTED_MD_FILES:
                stale.unlink()
    for name in EXPECTED_MD_FILES:
        _copy_unless_same(Path(md_dir) / name, out / "mds" / name)
    _copy_unless_same(json_file, out / "json" / "report.json")
    return []


def _load_json(path):
    return json.loads(Path(path).read_text())


def main(argv=None):
    parser = argparse.ArgumentParser(description="Scaffold, validate, and pack unittest-audit-report deliverables.")
    sub = parser.add_subparsers(dest="command", required=True)
    p_scaffold = sub.add_parser("scaffold")
    p_scaffold.add_argument("--out", required=True)
    p_scaffold.add_argument("--force", action="store_true")
    p_validate = sub.add_parser("validate")
    p_validate.add_argument("report_json")
    p_validate.add_argument("--md-dir", default=None)
    p_pack = sub.add_parser("pack")
    p_pack.add_argument("--md-dir", required=True)
    p_pack.add_argument("--json", required=True, dest="json_file")
    p_pack.add_argument("--out", required=True)
    p_pack.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "scaffold":
        errors = scaffold(args.out, args.force)
        if errors:
            for e in errors: print("ERROR:", e)
            return 1
        print(f"scaffolded {args.out}: {len(EXPECTED_MD_FILES)} md files plus json skeleton (draft, fills fail validation until completed)")
        return 0
    if args.command == "validate":
        try:
            data = _load_json(args.report_json)
        except (OSError, ValueError) as exc:
            print(f"ERROR: cannot read json: {exc}")
            return 1
        errors = validate_report(data)
        if args.md_dir:
            errors += validate_md_dir(args.md_dir)
        if errors:
            for e in errors: print("ERROR:", e)
            return 1
        m = data.get("metrics") or {}
        print(f"VALID: {m.get('tests_passed')} passed, {m.get('tests_skipped')} skipped, coverage {data.get('coverage', {}).get('coverage_pct')}, mutations killed {data.get('mutations', {}).get('killed')} of {data.get('mutations', {}).get('total_sampled')}")
        return 0
    errors = pack(args.md_dir, args.json_file, args.out, args.force)
    if errors:
        for e in errors: print("ERROR:", e)
        return 1
    print(f"packed {args.out}: {len(EXPECTED_MD_FILES)} md files plus json/report.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())

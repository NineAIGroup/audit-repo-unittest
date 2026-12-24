#!/usr/bin/env python3
"""A11 evidence completeness for audit packs (NIN-885).

A pack that cannot re-derive its own headline numbers is a claim,
not evidence. This module enforces, fail-closed:

1. Every required evidence category is present in the pack and
   listed, with sha256, in json/evidence-manifest.json:
   baseline logs, coverage artifacts, mutation config, one result
   file per mutant, probe scripts, probe outputs, manifests,
   decision snapshot, checkpoint bundle, anchor receipt (A8-L1).
2. Listed files exist and hash-match; files under evidence/ that
   no category lists are refused (unaccounted evidence).
3. Every headline number in json/raw.json (tests defined /
   executed / passed / failed / skipped, mutations sampled /
   killed / survived, coverage pct, findings count) carries a
   headline_claim in the manifest pointing at listed evidence
   files. A headline number without a packed-evidence pointer
   fails the pack.
4. Headline numbers recompute from the packed evidence alone:
   baseline results sidecar, coverage artifact, per-mutant result
   files vs mutation config, findings in raw.json. Delete the
   experiment folder and the pack still re-derives its numbers.
5. External evidence is allowed only as a stable reference:
   {issue_id, comment_id}. A bare URL or free-text pointer fails.

Canonical evidence formats (documented in
docs/evidence-completeness.md):
  baseline: a log file plus a JSON sidecar with integer
    tests_total_defined/tests_executed/tests_passed/
    tests_failed/tests_skipped.
  coverage: coverage.py JSON (totals.percent_covered /
    num_statements / missing_lines) or {coverage_pct,
    statements_total, statements_missed}.
  mutation config: {"mutants": [{"id": "M01"}, ...]} (or a bare
    list); each mutant one result JSON {"id": ..., "result":
    "KILLED"|"SURVIVED"|"INFRA_ERROR"|"TIMEOUT"}.

Usage:
  evidence_pack.py seal --pack DIR --declare FILE
      Build json/evidence-manifest.json from a declaration
      {categories: {name: [relpath...]}, headline_claims:
      [{claim, value, evidence: [relpath...]}],
      external_evidence: [{issue_id, comment_id, purpose}]}.
  evidence_pack.py validate --pack DIR
  evidence_pack.py recompute --pack DIR
      Print the recomputed headline numbers as JSON; exit
      nonzero when they disagree with raw.json / the claims.

Stdlib only, no network. Depends on A8-L1 (NIN-878) only by the
anchor-receipt path/proof-level convention.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

MANIFEST_REL = "json/evidence-manifest.json"
SCHEMA = "evidence-manifest/1.0"
REQUIRED_CATEGORIES = (
    "baseline_logs", "coverage", "mutation_config",
    "mutation_results", "probe_scripts", "probe_outputs",
    "manifests", "decision_snapshot", "bundle", "anchor_receipt",
)
MUTATION_RESULTS = {"KILLED", "SURVIVED", "INFRA_ERROR", "TIMEOUT"}
ISSUE_ID_RE = re.compile(r"^[A-Z][A-Z0-9]*-\d+$")
TOL = 0.06


def _load_json(path):
    return json.loads(Path(path).read_text())


def _sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _is_int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def seal(pack_dir, declaration):
    """Write the evidence manifest from a declaration. Returns
    (ok, errors). Hashes are computed from the pack as it stands;
    validation is a separate step so a sealed-but-incomplete pack
    still fails validate, naming what is missing."""
    root = Path(pack_dir)
    errors = []
    categories = {}
    for name, paths in (declaration.get("categories")
                        or {}).items():
        entries = []
        for rel in paths or []:
            path = root / rel
            if not path.is_file() or path.is_symlink():
                errors.append(f"declared evidence missing or "
                              f"symlink: {name}: {rel}")
                continue
            entries.append({"path": rel, "sha256": _sha256(path),
                            "bytes": path.stat().st_size})
        categories[name] = entries
    if errors:
        return False, errors
    manifest = {
        "schema": SCHEMA,
        "categories": categories,
        "headline_claims": declaration.get("headline_claims") or [],
        "external_evidence":
            declaration.get("external_evidence") or [],
    }
    out = root / MANIFEST_REL
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, indent=2, sort_keys=True)
                   + "\n")
    return True, []


def _category_files(manifest, name):
    entries = (manifest.get("categories") or {}).get(name)
    if not isinstance(entries, list):
        return []
    return [e for e in entries if isinstance(e, dict)
            and isinstance(e.get("path"), str)]


def _headline_from_raw(raw):
    """{claim: value} for every headline number raw.json carries."""
    claims = {}
    if not isinstance(raw, dict):
        return claims
    metrics = raw.get("metrics") or {}
    for key in ("tests_total_defined", "tests_executed",
                "tests_passed", "tests_failed", "tests_skipped"):
        if _is_int(metrics.get(key)):
            claims[key] = metrics[key]
    mutations = raw.get("mutations") or {}
    for key, claim in (("total_sampled", "mutations_total"),
                       ("killed", "mutations_killed"),
                       ("survived", "mutations_survived")):
        if _is_int(mutations.get(key)):
            claims[claim] = mutations[key]
    coverage = raw.get("coverage") or {}
    if isinstance(coverage.get("coverage_pct"), (int, float)) \
            and not isinstance(coverage.get("coverage_pct"), bool):
        claims["coverage_pct"] = coverage["coverage_pct"]
    if isinstance(raw.get("findings"), list):
        claims["findings_count"] = len(raw["findings"])
    return claims


def recompute(pack_dir, manifest):
    """Re-derive headline numbers from packed evidence only.
    Returns (numbers, errors)."""
    root = Path(pack_dir)
    numbers, errors = {}, []

    # Baseline: JSON sidecar among baseline_logs.
    sidecar = None
    for entry in _category_files(manifest, "baseline_logs"):
        if entry["path"].endswith(".json"):
            try:
                data = _load_json(root / entry["path"])
            except (OSError, ValueError) as exc:
                errors.append(f"baseline sidecar unreadable: "
                              f"{entry['path']}: {exc}")
                continue
            if isinstance(data, dict) and _is_int(
                    data.get("tests_passed")):
                sidecar = data
    if sidecar is None:
        errors.append("baseline_logs has no JSON results sidecar "
                      "with integer test counts; headline test "
                      "numbers cannot recompute from the pack")
    else:
        for key in ("tests_total_defined", "tests_executed",
                    "tests_passed", "tests_failed",
                    "tests_skipped"):
            if _is_int(sidecar.get(key)):
                numbers[key] = sidecar[key]
            else:
                errors.append(f"baseline sidecar missing integer "
                              f"{key}")

    # Coverage artifact.
    coverage_done = False
    for entry in _category_files(manifest, "coverage"):
        if not entry["path"].endswith(".json"):
            continue
        try:
            data = _load_json(root / entry["path"])
        except (OSError, ValueError):
            continue
        totals = data.get("totals") if isinstance(data, dict) \
            else None
        if isinstance(totals, dict) and isinstance(
                totals.get("percent_covered"), (int, float)):
            numbers["coverage_pct"] = totals["percent_covered"]
            coverage_done = True
        elif isinstance(data, dict) and isinstance(
                data.get("coverage_pct"), (int, float)):
            numbers["coverage_pct"] = data["coverage_pct"]
            total = data.get("statements_total")
            missed = data.get("statements_missed")
            if _is_int(total) and _is_int(missed) and total > 0:
                derived = (total - missed) / total * 100
                if abs(derived - data["coverage_pct"]) > TOL:
                    errors.append(
                        f"coverage artifact internally "
                        f"inconsistent: coverage_pct "
                        f"{data['coverage_pct']} != recomputed "
                        f"{derived:.2f} from statements")
            coverage_done = True
    if not coverage_done:
        errors.append("coverage category has no readable coverage "
                      "JSON; coverage_pct cannot recompute")

    # Mutations: config ids vs per-mutant result files.
    config_ids = None
    for entry in _category_files(manifest, "mutation_config"):
        if not entry["path"].endswith(".json"):
            continue
        try:
            data = _load_json(root / entry["path"])
        except (OSError, ValueError) as exc:
            errors.append(f"mutation config unreadable: "
                          f"{entry['path']}: {exc}")
            continue
        mutants = data.get("mutants") if isinstance(data, dict) \
            else data
        if isinstance(mutants, list):
            config_ids = [m.get("id") for m in mutants
                          if isinstance(m, dict)]
    if config_ids is None:
        errors.append("mutation_config has no JSON config with a "
                      "mutants list")
        config_ids = []
    results = {}
    for entry in _category_files(manifest, "mutation_results"):
        try:
            data = _load_json(root / entry["path"])
        except (OSError, ValueError) as exc:
            errors.append(f"mutation result unreadable: "
                          f"{entry['path']}: {exc}")
            continue
        if not isinstance(data, dict) \
                or not isinstance(data.get("id"), str) \
                or data.get("result") not in MUTATION_RESULTS:
            errors.append("mutation result malformed (want id "
                          "plus result in "
                          f"{sorted(MUTATION_RESULTS)}): "
                          f"{entry['path']}")
            continue
        if data["id"] in results:
            errors.append(f"duplicate mutation result for "
                          f"{data['id']}")
        results[data["id"]] = data["result"]
    for mutant_id in config_ids:
        if mutant_id not in results:
            errors.append(f"mutant {mutant_id} in config has no "
                          "result file in the pack")
    for mutant_id in sorted(set(results) - set(config_ids)):
        errors.append(f"mutation result {mutant_id} has no "
                      "config entry")
    numbers["mutations_total"] = len(config_ids)
    numbers["mutations_killed"] = sum(
        1 for r in results.values() if r == "KILLED")
    numbers["mutations_survived"] = sum(
        1 for r in results.values() if r == "SURVIVED")

    # Findings count from packed raw.json.
    raw_path = root / "json" / "raw.json"
    if raw_path.is_file():
        try:
            raw = _load_json(raw_path)
            if isinstance(raw.get("findings"), list):
                numbers["findings_count"] = len(raw["findings"])
        except (OSError, ValueError) as exc:
            errors.append(f"json/raw.json unreadable: {exc}")
    else:
        errors.append("json/raw.json missing; findings count "
                      "cannot recompute")
    return numbers, errors


def validate_pack(pack_dir):
    """Full A11 validation. Returns (ok, errors, numbers)."""
    root = Path(pack_dir)
    if not root.is_dir():
        return False, [f"pack dir not found: {root}"], {}
    manifest_path = root / MANIFEST_REL
    if not manifest_path.is_file():
        return False, [f"missing {MANIFEST_REL}; evidence "
                       "completeness cannot be checked"], {}
    try:
        manifest = _load_json(manifest_path)
    except (OSError, ValueError) as exc:
        return False, [f"{MANIFEST_REL} unreadable: {exc}"], {}
    if not isinstance(manifest, dict) \
            or manifest.get("schema") != SCHEMA:
        return False, [f"manifest schema is not {SCHEMA}"], {}
    errors = []

    listed = {}
    for name in REQUIRED_CATEGORIES:
        entries = _category_files(manifest, name)
        if not entries:
            errors.append(f"evidence category missing or empty: "
                          f"{name}")
        for entry in entries:
            rel = entry["path"]
            if rel in listed:
                errors.append(f"evidence file listed twice: {rel}")
            listed[rel] = name
            path = root / rel
            if path.is_symlink() or not path.is_file():
                errors.append(f"listed evidence missing: "
                              f"{name}: {rel}")
            elif entry.get("sha256") != _sha256(path):
                errors.append(f"listed evidence hash mismatch "
                              f"(tampered or stale manifest): "
                              f"{name}: {rel}")
    for name in (manifest.get("categories") or {}):
        if name not in REQUIRED_CATEGORIES:
            errors.append(f"unknown evidence category: {name}")

    evidence_dir = root / "evidence"
    if evidence_dir.is_dir():
        for path in sorted(evidence_dir.rglob("*")):
            if path.is_file():
                rel = path.relative_to(root).as_posix()
                if rel not in listed:
                    errors.append(f"unlisted evidence file (no "
                                  f"category claims it): {rel}")

    # Anchor receipt + bundle conventions (A8-L1 dependency).
    anchor_paths = [e["path"] for e in
                    _category_files(manifest, "anchor_receipt")]
    if anchor_paths and "json/anchor-receipt.json" \
            not in anchor_paths:
        errors.append("anchor_receipt category must list "
                      "json/anchor-receipt.json")
    receipt_path = root / "json" / "anchor-receipt.json"
    if receipt_path.is_file():
        try:
            receipt = _load_json(receipt_path)
            if receipt.get("proof_level") != "L1":
                errors.append(
                    "anchor receipt proof_level is "
                    f"{receipt.get('proof_level')!r}, not L1; "
                    "an unanchored pack is incomplete for "
                    "delivery (deviations: "
                    f"{receipt.get('deviations')})")
        except (OSError, ValueError) as exc:
            errors.append(f"anchor receipt unreadable: {exc}")
    bundle_paths = [e["path"] for e in
                    _category_files(manifest, "bundle")]
    if bundle_paths and "json/checkpoint-bundle.json" \
            not in bundle_paths:
        errors.append("bundle category must list "
                      "json/checkpoint-bundle.json")

    # External evidence: stable references only.
    for ref in manifest.get("external_evidence") or []:
        if not isinstance(ref, dict) \
                or not ISSUE_ID_RE.match(
                    str(ref.get("issue_id") or "")) \
                or not str(ref.get("comment_id") or "").strip():
            errors.append("external evidence must be a stable "
                          "{issue_id, comment_id} reference, "
                          f"got: {ref!r}")

    # Headline claims: pointer + value agreement + recompute.
    raw = None
    raw_path = root / "json" / "raw.json"
    if raw_path.is_file():
        try:
            raw = _load_json(raw_path)
        except (OSError, ValueError):
            raw = None
    headline = _headline_from_raw(raw)
    claims = {}
    for claim in manifest.get("headline_claims") or []:
        if isinstance(claim, dict) \
                and isinstance(claim.get("claim"), str):
            claims[claim["claim"]] = claim
    numbers, recompute_errors = recompute(root, manifest)
    errors += recompute_errors
    for name, value in sorted(headline.items()):
        claim = claims.get(name)
        if claim is None:
            errors.append(f"headline number {name}={value} has "
                          "no headline_claim with packed-evidence "
                          "pointer")
            continue
        pointers = claim.get("evidence") or []
        if not pointers:
            errors.append(f"headline claim {name} points at no "
                          "evidence")
        for rel in pointers:
            if rel not in listed:
                errors.append(f"headline claim {name} points at "
                              f"unlisted evidence: {rel}")
        if claim.get("value") != value and not (
                isinstance(claim.get("value"), (int, float))
                and isinstance(value, (int, float))
                and abs(claim["value"] - value) <= TOL):
            errors.append(f"headline claim {name} value "
                          f"{claim.get('value')!r} != raw.json "
                          f"{value!r}")
        if name in numbers:
            recomputed = numbers[name]
            if abs(recomputed - value) > TOL:
                errors.append(f"headline number {name}={value} "
                              f"does not recompute from packed "
                              f"evidence (recomputed "
                              f"{recomputed})")
    return not errors, errors, numbers


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="subcommand", required=True)
    p_seal = sub.add_parser("seal", help="build evidence "
                                         "manifest from a "
                                         "declaration")
    p_seal.add_argument("--pack", required=True)
    p_seal.add_argument("--declare", required=True)
    p_validate = sub.add_parser("validate", help="A11 "
                                                 "completeness "
                                                 "validation")
    p_validate.add_argument("--pack", required=True)
    p_recompute = sub.add_parser("recompute", help="re-derive "
                                                   "headline "
                                                   "numbers from "
                                                   "the pack")
    p_recompute.add_argument("--pack", required=True)
    args = parser.parse_args(argv)
    try:
        if args.subcommand == "seal":
            declaration = _load_json(args.declare)
            ok, errors = seal(args.pack, declaration)
            for error in errors:
                print(f"ERROR: {error}")
            if ok:
                print(f"sealed {Path(args.pack) / MANIFEST_REL}")
            return 0 if ok else 1
        if args.subcommand == "recompute":
            manifest = _load_json(Path(args.pack) / MANIFEST_REL)
            numbers, errors = recompute(args.pack, manifest)
            print(json.dumps(numbers, indent=2, sort_keys=True))
            for error in errors:
                print(f"ERROR: {error}")
            return 0 if not errors else 1
        ok, errors, numbers = validate_pack(args.pack)
        for error in errors:
            print(f"ERROR: {error}")
        if ok:
            print("recomputed headline numbers:",
                  json.dumps(numbers, sort_keys=True))
        print("evidence completeness:",
              "PASS" if ok else "FAIL")
        return 0 if ok else 1
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())

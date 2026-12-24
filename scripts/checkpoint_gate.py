#!/usr/bin/env python3
"""Checkpoint gate evidence bundle: record and validate CP-A..CP-D.

The playbook (AGENT.md) says each checkpoint passes an independent
read-only reviewer before the next phase starts. Prose alone did not
enforce that: a real audit finished every phase first and had the
gates judged retrospectively, so the formal gates failed while the
content was sound. This tool makes the gate a structure instead:

- A bundle (JSON) holds the author session, per-phase start/end
  stamps, and one record per gate: content verdict, claimed formal
  verdict, reviewer session, review time, evidence files with
  sha256, and a checklist with the required ids for that gate.
- `validate` recomputes the formal verdict from the bundle and the
  evidence files on disk. Formal PASS requires all of: content
  PASS, reviewer session different from the author session, review
  stamped after the gated phase ended and before the next phase
  started (CP-D: before handback), every required checklist item
  present exactly once and passing (duplicate checklist ids are a
  formal-FAIL reason, never last-wins; unknown checklist ids are
  rejected as an error by both `record` and `validate`), every
  evidence file present inside the root (symlinks escaping the
  root are refused, as in `record`) with a matching hash, and no
  recorded deviation. A retrospective review, a
  self-review, missing or tampered evidence, or a deviation can
  still be recorded honestly, but the computed formal verdict is
  FAIL, and claiming PASS is a validation error. Content verdict
  and formal verdict stay separate fields throughout.
- `init`, `phase`, and `record` stamp times from the clock at the
  moment they run; there is no option to supply a past time, so the
  normal flow cannot backdate a gate. Hand-editing the bundle is
  still possible, which is why validation recomputes everything
  from evidence hashes and phase stamps instead of trusting the
  claimed verdict. There is no trusted timestamp authority here:
  a bundle fabricated wholesale with consistent stamps and hashes
  cannot be detected by this tool alone. It proves internal
  consistency and contemporaneous structure, not absolute time.

Subcommands:
  init BUNDLE --author-session sha256:xxxxxxxxxxxx [--audit-id ID]
  phase BUNDLE {plan,setup,core,deliverable} --start|--end
  record BUNDLE --gate CP-A --content-verdict PASS|FAIL
      --reviewer-session sha256:xxxxxxxxxxxx
      --evidence PATH [--evidence PATH ...]
      --check ID=pass|fail [--check ID=pass|fail ...]
      [--deviation TEXT] [--root DIR]
      Evidence paths are stored relative to --root (default: the
      bundle's directory) and must live inside it. The formal
      verdict is computed, never supplied. A FAIL record may be
      superseded by a later record for the same gate while the
      next phase has not started (fix round); a PASS is final.
  validate BUNDLE [--root DIR] [--require-complete]
      Exit 1 lists every error. A non-null handback_at that is not
      ISO-8601 with timezone is a validation error. --require-
      complete also requires all four formal verdicts to compute
      to PASS and a valid handback_at stamp: complete means the
      work has been handed back, so CP-D timing must be provable
      against that stamp, not merely uncontradicted by its absence.

Stdlib only.
"""
import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = "checkpoint-gate/1.0"
GATES = ["CP-A", "CP-B", "CP-C", "CP-D"]
PHASES = ["plan", "setup", "core", "deliverable"]
GATE_PHASE = dict(zip(GATES, PHASES))
NEXT_PHASE = {"CP-A": "setup", "CP-B": "core", "CP-C": "deliverable",
              "CP-D": None}
REQUIRED_CHECKS = {
    "CP-A": ["requirement_coverage", "safety", "gate_placement",
             "fallbacks"],
    "CP-B": ["clean_tree", "manifests", "pins", "script_review",
             "isolation"],
    "CP-C": ["baseline_recomputed", "mutations_recomputed",
             "prototype_red_green", "revert_proof"],
    "CP-D": ["numbers_recomputed", "human_machine_agree",
             "evidence_paths", "original_untouched", "limits"],
}
VERDICTS = ("PASS", "FAIL", "PENDING")
# Anchoring is by fullmatch() at every call site, never match()
# with $: $ also matches just before a trailing newline, so
# "sha256:aaaaaaaaaaaa\n" would pass as a session id distinct
# from the author session and fake reviewer independence.
SESSION_RE = re.compile(r"sha256:[0-9a-f]{12}")
SHA256_RE = re.compile(r"[0-9a-f]{64}")


def _now():
    # Microsecond precision: with whole seconds, a phase end, the
    # review, and the next phase start inside one second all stamp
    # equal and the review reads as retrospective (reviewed_at >=
    # next started_at) even when the order was correct.
    return datetime.now(timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%S.%fZ")


def _parse_ts(value):
    """ISO-8601 with timezone -> aware datetime, else None."""
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo is not None else None


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_bundle(path):
    return json.loads(Path(path).read_text())


def _save_bundle(path, data):
    Path(path).write_text(json.dumps(data, indent=2) + "\n")


def new_bundle(author_session, audit_id=None):
    return {
        "schema_version": SCHEMA_VERSION,
        "audit_id": audit_id,
        "author_session": author_session,
        "handback_at": None,
        "phases": {p: {"started_at": None, "ended_at": None}
                   for p in PHASES},
        "checkpoints": [
            {"gate": g, "content_verdict": "PENDING",
             "formal_verdict": "PENDING", "reviewer_session": None,
             "reviewed_at": None, "evidence": [], "checklist": [],
             "deviation": None}
            for g in GATES
        ],
    }


def _gate_entry(data, gate):
    for entry in data.get("checkpoints", []):
        if isinstance(entry, dict) and entry.get("gate") == gate:
            return entry
    return None


def _formal_reasons(data, entry, root):
    """Reasons this gate cannot compute to formal PASS.

    Empty list means formal PASS, assuming content PASS. PENDING
    content is handled by the caller.
    """
    gate = entry.get("gate")
    reasons = []
    if entry.get("content_verdict") != "PASS":
        reasons.append(f"content verdict is "
                       f"{entry.get('content_verdict')!r}, not PASS")
    reviewer = entry.get("reviewer_session")
    if not (isinstance(reviewer, str) and SESSION_RE.fullmatch(reviewer)):
        reasons.append("reviewer_session missing or not in "
                       "sha256:<12 hex> redacted form")
    elif reviewer == data.get("author_session"):
        reasons.append("reviewer_session equals author_session "
                       "(self-review)")
    reviewed = _parse_ts(entry.get("reviewed_at"))
    if reviewed is None:
        reasons.append("reviewed_at missing or not ISO-8601 with "
                       "timezone")
    phases = data.get("phases") or {}
    phase = phases.get(GATE_PHASE.get(gate), {}) \
        if isinstance(phases, dict) else {}
    ended = _parse_ts(phase.get("ended_at")) \
        if isinstance(phase, dict) else None
    if ended is None:
        reasons.append(f"phase {GATE_PHASE.get(gate)} has no ended_at "
                       "stamp, so review timing cannot be proven")
    elif reviewed is not None and reviewed < ended:
        reasons.append("reviewed_at is before the gated phase ended")
    nxt = NEXT_PHASE.get(gate)
    if nxt is not None:
        nxt_phase = phases.get(nxt, {}) if isinstance(phases, dict) \
            else {}
        nxt_started = _parse_ts(nxt_phase.get("started_at")) \
            if isinstance(nxt_phase, dict) else None
        if nxt_started is not None and reviewed is not None \
                and reviewed >= nxt_started:
            reasons.append(
                f"retrospective review: reviewed_at is not before "
                f"next phase {nxt} started_at")
    else:
        # CP-D timing is proven against handback_at. A malformed
        # non-null stamp proves nothing, so it is a formal-FAIL
        # reason here and a validation error in validate_bundle;
        # it must never read as "no deadline". Null (not yet
        # handed back) is allowed at record time; completeness is
        # enforced by --require-complete in validate_bundle.
        handback_raw = data.get("handback_at")
        handback = _parse_ts(handback_raw)
        if handback_raw is not None and handback is None:
            reasons.append("handback_at is malformed (not ISO-8601 "
                           "with timezone), so CP-D review timing "
                           "cannot be proven")
        elif handback is not None and reviewed is not None \
                and reviewed >= handback:
            reasons.append("retrospective review: reviewed_at is "
                           "not before handback_at")
    checklist = entry.get("checklist")
    if not isinstance(checklist, list) or not checklist:
        reasons.append("checklist is empty")
        checklist = []
    by_id = {}
    required = REQUIRED_CHECKS.get(gate, [])
    for item in checklist:
        if not (isinstance(item, dict)
                and isinstance(item.get("id"), str)):
            reasons.append("checklist item is not an object with "
                           "a string id")
            continue
        cid = item["id"]
        if cid in by_id:
            # Never last-wins: safety=fail followed by safety=pass
            # must not compute to formal PASS.
            reasons.append(f"duplicate checklist item id: {cid} "
                           "(each required id exactly once)")
            continue
        by_id[cid] = item.get("status")
        if cid not in required:
            # Unknown ids are rejected, not ignored: record
            # refuses them and validate reports an error (see
            # validate_bundle), so an extra failing item cannot
            # hide beside the required ones.
            reasons.append(f"unknown checklist item id: {cid} "
                           f"(not a required {gate} check)")
    for req in REQUIRED_CHECKS.get(gate, []):
        if req not in by_id:
            reasons.append(f"required checklist item missing: {req}")
        elif by_id[req] != "pass":
            reasons.append(f"required checklist item not passing: "
                           f"{req}={by_id[req]!r}")
    evidence = entry.get("evidence")
    if not isinstance(evidence, list) or not evidence:
        reasons.append("evidence list is empty")
        evidence = []
    for ev in evidence:
        if not isinstance(ev, dict):
            reasons.append("evidence entry is not an object")
            continue
        rel = ev.get("path")
        digest = ev.get("sha256")
        if not isinstance(rel, str) or not rel \
                or Path(rel).is_absolute() or ".." in Path(rel).parts:
            reasons.append(f"evidence path must be relative and stay "
                           f"inside the root: {rel!r}")
            continue
        if not (isinstance(digest, str) and SHA256_RE.fullmatch(digest)):
            reasons.append(f"evidence {rel}: sha256 missing or "
                           "malformed")
            continue
        # Resolve before trusting the path, as record does: a
        # symlink (or symlinked directory) inside the root that
        # points outside it is an escape, even with a hash that
        # matches the outside file.
        resolved_root = Path(root).resolve()
        target = (resolved_root / rel).resolve()
        try:
            target.relative_to(resolved_root)
        except ValueError:
            reasons.append(f"evidence path escapes the root "
                           f"(symlink?): {rel}")
            continue
        if not target.is_file():
            reasons.append(f"evidence file missing: {rel}")
        elif _sha256(target) != digest:
            reasons.append(f"evidence hash mismatch (tampered or "
                           f"stale): {rel}")
    if entry.get("deviation"):
        reasons.append("deviation recorded; a deviation is honest "
                       "record, never a formal PASS")
    return reasons


def validate_bundle(data, root, require_complete=False):
    """Return (errors, computed) where computed maps gate -> formal
    verdict recomputed from evidence, timing, and independence."""
    errors = []
    computed = {}
    if not isinstance(data, dict):
        return ["bundle top level must be a JSON object"], computed
    if data.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"schema_version must be {SCHEMA_VERSION!r}, "
                      f"got {data.get('schema_version')!r}")
    author = data.get("author_session")
    if not (isinstance(author, str) and SESSION_RE.fullmatch(author)):
        errors.append("author_session missing or not in "
                      "sha256:<12 hex> redacted form")
    handback_raw = data.get("handback_at")
    if handback_raw is not None and _parse_ts(handback_raw) is None:
        errors.append("handback_at is not ISO-8601 with timezone: "
                      f"{handback_raw!r}")
    phases = data.get("phases")
    if not isinstance(phases, dict):
        errors.append("phases must be an object")
        phases = {}
    prev_end = None
    for name in PHASES:
        phase = phases.get(name)
        if not isinstance(phase, dict):
            errors.append(f"phases.{name} missing or not an object")
            continue
        started = _parse_ts(phase.get("started_at"))
        ended = _parse_ts(phase.get("ended_at"))
        for field, value in (("started_at", phase.get("started_at")),
                             ("ended_at", phase.get("ended_at"))):
            if value is not None and _parse_ts(value) is None:
                errors.append(f"phases.{name}.{field} is not "
                              "ISO-8601 with timezone")
        if started is not None and ended is not None \
                and ended < started:
            errors.append(f"phases.{name} ends before it starts")
        if prev_end is not None and started is not None \
                and started < prev_end:
            errors.append(f"phases.{name} starts before the previous "
                          "phase ended (phases out of order)")
        if ended is not None:
            prev_end = ended
    entries = data.get("checkpoints")
    if not isinstance(entries, list):
        return errors + ["checkpoints must be an array"], computed
    seen = [e.get("gate") if isinstance(e, dict) else None
            for e in entries]
    if seen != GATES:
        errors.append(f"checkpoints must list {GATES} exactly once, "
                      f"in order; got {seen}")
    for entry in entries:
        if not isinstance(entry, dict):
            errors.append("checkpoints entries must be objects")
            continue
        gate = entry.get("gate")
        if gate not in GATES:
            continue
        # Unknown checklist ids are a validation error, not
        # silently ignored extra items (record refuses them too).
        # Duplicate ids stay a formal-FAIL reason via
        # _formal_reasons, so an honest formal FAIL still
        # validates; an unknown id is outside the schema.
        checklist = entry.get("checklist")
        if isinstance(checklist, list):
            for item in checklist:
                if isinstance(item, dict) \
                        and isinstance(item.get("id"), str) \
                        and item["id"] not in REQUIRED_CHECKS[gate]:
                    errors.append(
                        f"{gate}: unknown checklist item id: "
                        f"{item['id']} (not a required {gate} "
                        "check)")
        content = entry.get("content_verdict")
        claimed = entry.get("formal_verdict")
        if content not in VERDICTS:
            errors.append(f"{gate}: content_verdict invalid "
                          f"{content!r}")
            continue
        if claimed not in VERDICTS:
            errors.append(f"{gate}: formal_verdict invalid "
                          f"{claimed!r}")
            continue
        if content == "PENDING":
            computed[gate] = "PENDING"
            if claimed != "PENDING":
                errors.append(f"{gate}: formal_verdict {claimed} "
                              "claimed while content is PENDING")
            nxt = NEXT_PHASE[gate]
            if nxt is not None:
                nxt_phase = phases.get(nxt) or {}
                if isinstance(nxt_phase, dict) \
                        and nxt_phase.get("started_at"):
                    errors.append(
                        f"{gate}: still PENDING but next phase {nxt} "
                        "already started (gate skipped)")
                    computed[gate] = "FAIL"
            continue
        reasons = _formal_reasons(data, entry, root)
        computed[gate] = "PASS" if not reasons else "FAIL"
        if claimed != computed[gate]:
            errors.append(
                f"{gate}: formal_verdict claimed {claimed} but "
                f"recomputes to {computed[gate]}: "
                + "; ".join(reasons or ["all formal conditions met"]))
    if require_complete:
        for gate in GATES:
            if computed.get(gate) != "PASS":
                errors.append(f"{gate}: formal verdict computes to "
                              f"{computed.get(gate)}, "
                              "--require-complete needs PASS")
        # Complete means handed back: without a valid handback_at
        # stamp there is no deadline CP-D was proven against, so
        # a null/absent stamp fails --require-complete even if
        # every gate computes PASS. (A malformed stamp already
        # errored above and fails CP-D formally.)
        if handback_raw is None:
            errors.append("handback_at is null/absent, "
                          "--require-complete needs a valid "
                          "handback_at stamp (complete means "
                          "handed back)")
    return errors, computed


def cmd_init(args):
    if not SESSION_RE.fullmatch(args.author_session or ""):
        print("ERROR: --author-session must be sha256:<12 hex>")
        return 1
    if Path(args.bundle).exists() and not args.force:
        print(f"ERROR: bundle exists, pass --force to overwrite: "
              f"{args.bundle}")
        return 1
    Path(args.bundle).parent.mkdir(parents=True, exist_ok=True)
    _save_bundle(args.bundle,
                 new_bundle(args.author_session, args.audit_id))
    print(f"initialised {args.bundle}: CP-A..CP-D PENDING")
    return 0


def cmd_phase(args):
    try:
        data = _load_bundle(args.bundle)
    except (OSError, ValueError) as exc:
        print(f"ERROR: cannot read bundle: {exc}")
        return 1
    phase = data.setdefault("phases", {}).setdefault(
        args.phase, {"started_at": None, "ended_at": None})
    field = "started_at" if args.start else "ended_at"
    if phase.get(field):
        print(f"ERROR: phases.{args.phase}.{field} already stamped "
              f"{phase[field]}; stamps are not rewritten")
        return 1
    if args.end and not phase.get("started_at"):
        print(f"ERROR: phases.{args.phase} has no started_at stamp")
        return 1
    phase[field] = _now()
    _save_bundle(args.bundle, data)
    print(f"phases.{args.phase}.{field} = {phase[field]}")
    return 0


def cmd_record(args):
    root = Path(args.root).resolve() if args.root \
        else Path(args.bundle).resolve().parent
    try:
        data = _load_bundle(args.bundle)
    except (OSError, ValueError) as exc:
        print(f"ERROR: cannot read bundle: {exc}")
        return 1
    entry = _gate_entry(data, args.gate)
    if entry is None:
        print(f"ERROR: no checkpoint entry for {args.gate}")
        return 1
    if entry.get("formal_verdict") == "PASS":
        print(f"ERROR: {args.gate} already formal PASS; a passed "
              "gate is final")
        return 1
    nxt = NEXT_PHASE[args.gate]
    if nxt is not None:
        nxt_phase = (data.get("phases") or {}).get(nxt) or {}
        if isinstance(nxt_phase, dict) and nxt_phase.get("started_at"):
            print(f"ERROR: next phase {nxt} already started; "
                  f"{args.gate} can no longer be recorded as a "
                  "phase-time gate (record the deviation honestly "
                  "in the report instead)")
            return 1
    evidence = []
    for raw in args.evidence or []:
        target = Path(raw)
        if not target.is_absolute():
            target = (Path.cwd() / target)
        target = target.resolve()
        try:
            rel = target.relative_to(root)
        except ValueError:
            print(f"ERROR: evidence must live inside root {root}: "
                  f"{raw}")
            return 1
        if not target.is_file():
            print(f"ERROR: evidence file missing: {raw}")
            return 1
        evidence.append({"path": rel.as_posix(),
                         "sha256": _sha256(target)})
    checklist = []
    seen_ids = set()
    for raw in args.check or []:
        if "=" not in raw:
            print(f"ERROR: --check wants ID=pass|fail, got {raw!r}")
            return 1
        cid, status = raw.split("=", 1)
        if status not in ("pass", "fail"):
            print(f"ERROR: --check {cid}: status must be pass|fail")
            return 1
        if cid in seen_ids:
            print(f"ERROR: duplicate --check id: {cid} (each "
                  "required id exactly once; duplicates are "
                  "rejected, never last-wins)")
            return 1
        if cid not in REQUIRED_CHECKS[args.gate]:
            print(f"ERROR: unknown --check id: {cid} (not a "
                  f"required {args.gate} check; unknown ids are "
                  "rejected)")
            return 1
        seen_ids.add(cid)
        checklist.append({"id": cid, "status": status})
    entry.update({
        "content_verdict": args.content_verdict,
        "reviewer_session": args.reviewer_session,
        "reviewed_at": _now(),
        "evidence": evidence,
        "checklist": checklist,
        "deviation": args.deviation,
    })
    reasons = _formal_reasons(data, entry, root)
    entry["formal_verdict"] = "PASS" if not reasons else "FAIL"
    _save_bundle(args.bundle, data)
    print(f"{args.gate}: content {args.content_verdict}, formal "
          f"{entry['formal_verdict']}"
          + ("" if not reasons else ": " + "; ".join(reasons)))
    return 0 if entry["formal_verdict"] == "PASS" \
        or args.content_verdict == "FAIL" else 1


def cmd_validate(args):
    root = Path(args.root) if args.root \
        else Path(args.bundle).resolve().parent
    try:
        data = _load_bundle(args.bundle)
    except (OSError, ValueError) as exc:
        print(f"ERROR: cannot read bundle: {exc}")
        return 1
    errors, computed = validate_bundle(
        data, root, require_complete=args.require_complete)
    if errors:
        for e in errors:
            print("ERROR:", e)
        return 1
    summary = ", ".join(f"{g} formal {computed.get(g)}"
                        for g in GATES)
    print(f"VALID: {args.bundle} ({summary})")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Record and validate checkpoint gate evidence "
                    "bundles (CP-A..CP-D).")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("init")
    p.add_argument("bundle")
    p.add_argument("--author-session", required=True)
    p.add_argument("--audit-id", default=None)
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_init)
    p = sub.add_parser("phase")
    p.add_argument("bundle")
    p.add_argument("phase", choices=PHASES)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--start", action="store_true")
    group.add_argument("--end", action="store_true")
    p.set_defaults(func=cmd_phase)
    p = sub.add_parser("record")
    p.add_argument("bundle")
    p.add_argument("--gate", required=True, choices=GATES)
    p.add_argument("--content-verdict", required=True,
                   choices=("PASS", "FAIL"))
    p.add_argument("--reviewer-session", required=True)
    p.add_argument("--evidence", action="append", default=[])
    p.add_argument("--check", action="append", default=[])
    p.add_argument("--deviation", default=None)
    p.add_argument("--root", default=None)
    p.set_defaults(func=cmd_record)
    p = sub.add_parser("validate")
    p.add_argument("bundle")
    p.add_argument("--root", default=None)
    p.add_argument("--require-complete", action="store_true")
    p.set_defaults(func=cmd_validate)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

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
  advance BUNDLE --to {plan,setup,core,deliverable}
      Start a phase only when the gate before it computes to
      formal PASS (plan needs no gate). Refuses, exit 1, when the
      gate is PENDING, FAIL, retrospective, or skipped, so the
      next phase cannot be stamped into existence past a failed
      checkpoint. `phase --start` enforces the same rule.
  handback BUNDLE
      Stamp handback time. CP-D must already be recorded; after
      handback no gate record can be added or superseded.

Every mutating command appends to a hash-chained ledger inside the
bundle. Each entry carries a digest of the bundle state (schema
version, audit id, author, phases, checkpoints, handback) after the
mutation, chained to the previous entry. Validation recomputes the
chain and requires the last entry to match the current state, so
editing a stamp, verdict, or evidence hash after the fact breaks
validation instead of quietly rewriting history. Mutating commands
also verify the existing ledger before sealing a new entry, so a
hand-edited state cannot be laundered by the next normal command.
A FAIL or deviation entry is never converted to PASS; superseding
it appends a new entry — unless the ledger itself is rewritten or
rolled back, which a local hash chain cannot detect (the wholesale
fabrication limit above).

Tool identity (A7): every new bundle records which tool created it
under `tool`: name, version, git commit (or null with a reason when
the toolkit is not a git checkout), a deterministic source-tree
sha256 over the whole scripts/ tree (NIN-904: every shipped
script, not only gate/pack, so editing auditctl or an adapter
changes the hash), adapter name+version (null with a reason;
adapter identity is recorded in adapter evidence), and the
bundle schema version. The identity block is inside the ledger
state digest, so editing or stripping it after sealing breaks
validation. `validate` prints the validator's own identity and the
bundle's recorded identity; a major tool/schema version mismatch
refuses with an actionable error, a minor/patch difference warns,
and a legacy bundle with no `tool` block still validates with a
clear LEGACY warning (its ledger digest predates the identity
block and is recomputed exactly as sealed). A recorded source hash
differing from the validator's is a warning, not a failure:
different tool builds legitimately differ, and the recorded
identity is provenance. Tampering with the identity without
resealing fails the ledger; resealing a fabricated bundle wholesale
remains the limit above.

Stdlib only.
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = "checkpoint-gate/1.0"
TOOL_NAME = "audit-repo-unittest"
TOOL_VERSION = "1.0.0"
# NIN-904: the recorded binary_sha256 is a source-tree hash over
# the WHOLE scripts/ tree (there is no compiled binary). Hashing
# only checkpoint_gate.py + report_pack.py left auditctl/adapter
# edits invisible to the pinned identity. Discovery is dynamic
# (see tool_source_files) so a new script is hashed automatically;
# TOOL_SOURCE_FILES is kept as the minimum core that must exist.
TOOL_SOURCE_FILES = ("scripts/checkpoint_gate.py",
                     "scripts/report_pack.py")
TOOL_SOURCE_DIR = "scripts"
ADAPTER_NONE_REASON = ("adapter identity is recorded per run in "
                       "adapter evidence, not in the bundle; the "
                       "bundle pins the whole scripts/ tree")
PLACEHOLDER_SHA256 = "0" * 64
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
VERSION_RE = re.compile(r"(\d+)\.(\d+)\.(\d+)")
SCHEMA_RE = re.compile(r"checkpoint-gate/(\d+)\.(\d+)")
GIT_COMMIT_RE = re.compile(r"[0-9a-f]{40}")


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


def _toolkit_root():
    return Path(__file__).resolve().parent.parent


def tool_source_files(root):
    """Sorted relpaths of every file under root/scripts/.

    Whole tree (NIN-904), excluding bytecode caches. Symlinked
    files are listed (and hash as MISSING in _source_tree_sha256
    when they resolve outside root); symlinked directories are
    not descended into.
    """
    root = Path(root).resolve()
    base = root / TOOL_SOURCE_DIR
    found = []
    if base.is_dir() and not base.is_symlink():
        stack = [base]
        while stack:
            current = stack.pop()
            for entry in sorted(current.iterdir(),
                                  key=lambda p: p.name):
                if entry.name == "__pycache__":
                    continue
                if entry.is_dir() and not entry.is_symlink():
                    stack.append(entry)
                elif entry.suffix != ".pyc":
                    found.append(
                        entry.relative_to(root).as_posix())
    for rel in TOOL_SOURCE_FILES:
        if rel not in found:
            found.append(rel)
    return sorted(found)


def _source_tree_sha256(root, relpaths=None):
    """Deterministic hash over the named source files under root.

    Content only: sorted relative paths plus each file's sha256,
    no timestamps or bytecode. A missing file, or one resolving
    outside root (symlink escape), hashes as an explicit MISSING
    marker instead of silently following it.
    """
    root = Path(root).resolve()
    if relpaths is None:
        relpaths = tool_source_files(root)
    h = hashlib.sha256()
    for rel in sorted(relpaths):
        target = (root / rel).resolve()
        try:
            target.relative_to(root)
            digest = _sha256(target) if target.is_file() else "MISSING"
        except (ValueError, OSError):
            digest = "MISSING"
        h.update(f"{rel}\0{digest}\n".encode())
    return h.hexdigest()


def _git_identity(root):
    """(commit, reason, dirty) for the toolkit checkout at root.

    Only a .git at the toolkit root itself counts: a toolkit copied
    into some other repo must not inherit that repo's commit.
    Unknown is recorded as null with a reason, never fabricated.
    """
    root = Path(root)
    if not (root / ".git").exists():
        return None, ("toolkit is not a git checkout (no .git at "
                      "the toolkit root)"), None
    try:
        head = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=5)
        commit = head.stdout.strip()
        if head.returncode != 0 \
                or not GIT_COMMIT_RE.fullmatch(commit):
            return None, "git rev-parse HEAD failed", None
        status = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain", "--",
             TOOL_SOURCE_DIR],
            capture_output=True, text=True, timeout=5)
        dirty = bool(status.stdout.strip()) \
            if status.returncode == 0 else None
        return commit, None, dirty
    except (OSError, subprocess.TimeoutExpired):
        return None, "git not available to read the toolkit commit", \
            None


_identity_cache = {}


def tool_identity(root=None):
    """Identity of the running tool, recorded in new bundles.

    Cached per process on (root, source file stats, .git/HEAD):
    git subprocesses per bundle creation made the test suite
    crawl, and a CLI run computes it once anyway. A source edit
    changes the stat key and recomputes.
    """
    root = Path(root) if root is not None else _toolkit_root()
    source_files = tool_source_files(root)
    stats = []
    for rel in source_files:
        try:
            st = (root / rel).stat()
            stats.append((rel, st.st_mtime_ns, st.st_size))
        except OSError:
            stats.append((rel, None, None))
    try:
        head = (root / ".git" / "HEAD").read_text().strip()
    except OSError:
        head = None
    # A branch advancing changes the ref file, not HEAD itself.
    ref_stats = []
    for rel in ([head[5:]] if head and head.startswith("ref: ")
                else []) + ["packed-refs"]:
        try:
            st = (root / ".git" / rel).stat()
            ref_stats.append((rel, st.st_mtime_ns, st.st_size))
        except OSError:
            ref_stats.append((rel, None, None))
    key = (str(root.resolve()), tuple(stats), head,
           tuple(ref_stats))
    cached = _identity_cache.get(key)
    if cached is None:
        commit, reason, dirty = _git_identity(root)
        cached = {
            "name": TOOL_NAME,
            "version": TOOL_VERSION,
            "git_commit": commit,
            "git_commit_reason": reason,
            "git_dirty": dirty,
            "binary_sha256": _source_tree_sha256(
                root, source_files),
            "source_files": source_files,
            "adapter": {"name": None, "version": None,
                        "reason": ADAPTER_NONE_REASON},
            "schema_version": SCHEMA_VERSION,
        }
        _identity_cache[key] = cached
    # Deep copy: callers mutate bundle dicts, the cache must not
    # be poisoned by an edited identity.
    return json.loads(json.dumps(cached))


def skeleton_tool_identity():
    """Placeholder identity for the unsealed scaffold skeleton.

    Clearly not a real tool identity (zero hash); validate warns
    on it and refuses it beside a formal PASS claim.
    """
    return {
        "name": TOOL_NAME,
        "version": TOOL_VERSION,
        "git_commit": None,
        "git_commit_reason": ("skeleton placeholder; initialise a "
                              "real bundle with checkpoint_gate.py "
                              "init"),
        "git_dirty": None,
        "binary_sha256": PLACEHOLDER_SHA256,
        # Placeholder marker only; a real bundle lists every
        # file under scripts/ (tool_source_files).
        "source_files": [TOOL_SOURCE_DIR + "/"],
        "adapter": {"name": None, "version": None,
                    "reason": ADAPTER_NONE_REASON},
        "schema_version": SCHEMA_VERSION,
    }


def format_tool_identity(tool, label="tool", legacy=False):
    """One-line identity summary for validate output. legacy=True
    is the pre-A7 no-tool-key case; a present-but-null identity is
    malformed, not legacy."""
    if legacy:
        return (f"{label}: LEGACY bundle, no tool identity "
                "recorded (pre-A7); provenance unknown")
    if not isinstance(tool, dict):
        return f"{label}: malformed tool identity {tool!r}"
    commit = tool.get("git_commit") or \
        f"unknown ({tool.get('git_commit_reason') or 'no reason recorded'})"
    adapter = tool.get("adapter")
    if isinstance(adapter, dict) and adapter.get("name"):
        adapter_text = f"{adapter['name']} {adapter.get('version')}"
    else:
        adapter_text = "none"
    return (f"{label}: {tool.get('name')} {tool.get('version')} "
            f"schema {tool.get('schema_version')} "
            f"git_commit {commit} "
            f"binary_sha256 {tool.get('binary_sha256')} "
            f"adapter {adapter_text}")


def _load_bundle(path):
    return json.loads(Path(path).read_text())


def _save_bundle(path, data):
    Path(path).write_text(json.dumps(data, indent=2) + "\n")


def new_bundle(author_session, audit_id=None, tool=None):
    return {
        "schema_version": SCHEMA_VERSION,
        "tool": tool if tool is not None else tool_identity(),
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
        "ledger": [],
    }


def skeleton_bundle(author_session, audit_id=None):
    """The pristine unsealed scaffold skeleton (placeholder tool
    identity, empty ledger). Detection of this exact shape is how
    report_pack tells 'no claim yet' from a real bundle."""
    return new_bundle(author_session, audit_id,
                      tool=skeleton_tool_identity())


def _gate_entry(data, gate):
    for entry in data.get("checkpoints", []):
        if isinstance(entry, dict) and entry.get("gate") == gate:
            return entry
    return None


def _state_digest(data):
    state = {k: data.get(k) for k in
             ("schema_version", "audit_id", "author_session",
              "handback_at", "phases", "checkpoints")}
    # Tool identity is sealed when present, so editing or
    # stripping it breaks the ledger. A legacy bundle sealed
    # before A7 has no tool key and its digest recomputes exactly
    # as originally sealed.
    if "tool" in data:
        state["tool"] = data.get("tool")
    canonical = json.dumps(state, sort_keys=True,
                           separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def seal_ledger(data, action, detail):
    """Append a hash-chained ledger entry for the current state."""
    ledger = data.setdefault("ledger", [])
    prev = ledger[-1]["hash"] if ledger else "0" * 64
    entry = {"seq": len(ledger) + 1, "ts": _now(), "action": action,
             "detail": detail, "state_digest": _state_digest(data),
             "prev_hash": prev}
    canonical = json.dumps(entry, sort_keys=True,
                           separators=(",", ":"))
    entry["hash"] = hashlib.sha256(canonical.encode()).hexdigest()
    ledger.append(entry)
    return entry


def _ledger_errors(data):
    ledger = data.get("ledger")
    if not isinstance(ledger, list) or not ledger:
        return ["ledger missing or empty; bundle state is unsealed"]
    errors = []
    prev = "0" * 64
    for i, entry in enumerate(ledger, start=1):
        if not isinstance(entry, dict):
            errors.append(f"ledger entry {i} is not an object")
            continue
        if entry.get("seq") != i:
            errors.append(f"ledger entry {i}: seq is "
                          f"{entry.get('seq')!r}")
        if entry.get("prev_hash") != prev:
            errors.append(f"ledger entry {i}: prev_hash does not "
                          "chain to the previous entry")
        body = {k: entry.get(k) for k in
                ("seq", "ts", "action", "detail", "state_digest",
                 "prev_hash")}
        canonical = json.dumps(body, sort_keys=True,
                               separators=(",", ":"))
        if entry.get("hash") != hashlib.sha256(
                canonical.encode()).hexdigest():
            errors.append(f"ledger entry {i}: hash mismatch "
                          "(entry edited after sealing)")
        prev = entry.get("hash")
    last = ledger[-1]
    if isinstance(last, dict) \
            and last.get("state_digest") != _state_digest(data):
        errors.append("bundle state does not match the last ledger "
                      "entry (stamps, verdicts, or evidence edited "
                      "after sealing)")
    return errors


def _mutation_blocker(data):
    """Why a mutating command must refuse this bundle, or None.

    The existing ledger must verify before any state changes, or a
    hand-edited bundle would be resealed by the next normal command
    and the edit laundered into a valid chain. Ledger only, not the
    full bundle: an honest mid-flow FAIL or PENDING gate is legal
    state to mutate from, and full validation would false-block it.
    """
    if not isinstance(data, dict):
        return "bundle top level must be a JSON object"
    errors = _ledger_errors(data)
    if errors:
        return ("existing ledger does not verify; refusing to "
                "mutate (a hand-edited bundle is not resealed): "
                + "; ".join(errors))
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


def _tool_identity_checks(data):
    """(errors, warnings) for the bundle's recorded tool identity.

    Major tool-version mismatch refuses; minor/patch difference,
    a different source hash, and a legacy bundle with no identity
    warn and validate. Malformed identity is an error, never a
    silent legacy pass.
    """
    errors, warnings = [], []
    if "tool" not in data:
        warnings.append(
            "LEGACY bundle: no tool identity recorded (pre-A7); "
            "which tool created it is unknown, validating on "
            "bundle content alone")
        return errors, warnings
    tool = data.get("tool")
    if not isinstance(tool, dict):
        return [f"tool identity must be an object, got {tool!r}; "
                "a stripped or nulled identity is not a legacy "
                "bundle"], warnings
    name = tool.get("name")
    if not (isinstance(name, str) and name):
        errors.append(f"tool.name missing or not a string: {name!r}")
    elif name != TOOL_NAME:
        warnings.append(f"bundle tool.name is {name!r}, this "
                        f"validator is {TOOL_NAME!r}")
    version = tool.get("version")
    match = VERSION_RE.fullmatch(version) \
        if isinstance(version, str) else None
    if match is None:
        errors.append(f"tool.version must be <major>.<minor>.<patch>, "
                      f"got {version!r}")
    else:
        bundle_major = int(match.group(1))
        current = tuple(int(p) for p in TOOL_VERSION.split("."))
        if bundle_major != current[0]:
            errors.append(
                f"tool major version mismatch: bundle was created "
                f"by {name} {version} (major {bundle_major}), this "
                f"validator is {TOOL_NAME} {TOOL_VERSION} (major "
                f"{current[0]}); refusing to validate across major "
                f"versions, use a major-{bundle_major} validator "
                "or re-create the bundle with this tool")
        elif tuple(int(p) for p in match.groups()) != current:
            warnings.append(
                f"bundle tool version {version} differs from "
                f"validator {TOOL_VERSION} (same major); "
                "validating with the identity above as provenance")
    commit = tool.get("git_commit")
    if commit is None:
        if not (isinstance(tool.get("git_commit_reason"), str)
                and tool["git_commit_reason"]):
            errors.append("tool.git_commit is null without a "
                          "git_commit_reason; unknown must say why")
    elif not (isinstance(commit, str)
              and GIT_COMMIT_RE.fullmatch(commit)):
        errors.append(f"tool.git_commit must be a 40-hex commit or "
                      f"null with a reason, got {commit!r}")
    if tool.get("git_dirty") not in (True, False, None):
        errors.append(f"tool.git_dirty must be true, false, or "
                      f"null, got {tool.get('git_dirty')!r}")
    digest = tool.get("binary_sha256")
    if not (isinstance(digest, str) and SHA256_RE.fullmatch(digest)):
        errors.append(f"tool.binary_sha256 must be 64 hex, got "
                      f"{digest!r}")
    elif digest == PLACEHOLDER_SHA256:
        warnings.append("tool identity is the skeleton placeholder "
                        "(zero binary_sha256), not a real tool "
                        "identity; initialise a real bundle with "
                        "checkpoint_gate.py init")
        entries = data.get("checkpoints")
        if isinstance(entries, list) and any(
                isinstance(e, dict)
                and e.get("formal_verdict") == "PASS"
                for e in entries):
            errors.append("placeholder tool identity beside a "
                          "formal PASS claim; a formal claim needs "
                          "a real bundle identity")
    elif digest != tool_identity()["binary_sha256"]:
        warnings.append(
            "bundle tool binary_sha256 differs from this "
            "validator's source hash (different tool build); "
            "the recorded identity is provenance, not a match "
            "requirement")
    source_files = tool.get("source_files")
    if not (isinstance(source_files, list) and source_files
            and all(isinstance(s, str) and s
                    for s in source_files)):
        errors.append(f"tool.source_files must be a non-empty list "
                      f"of paths, got {source_files!r}")
    elif source_files != tool_source_files(_toolkit_root()):
        warnings.append(
            "bundle tool.source_files differ from this "
            "validator's whole-scripts-tree list; hash coverage "
            "differs (pre-NIN-904 bundles hashed only "
            "checkpoint_gate.py + report_pack.py)")
    adapter = tool.get("adapter")
    if not isinstance(adapter, dict):
        errors.append(f"tool.adapter must be an object, got "
                      f"{adapter!r}")
    elif adapter.get("name") is None \
            and adapter.get("version") is None:
        if not (isinstance(adapter.get("reason"), str)
                and adapter["reason"]):
            errors.append("tool.adapter name/version are null "
                          "without a reason")
    elif not (isinstance(adapter.get("name"), str)
              and adapter["name"]
              and isinstance(adapter.get("version"), str)
              and adapter["version"]):
        errors.append(f"tool.adapter needs name+version strings or "
                      f"nulls with a reason, got {adapter!r}")
    if tool.get("schema_version") != data.get("schema_version"):
        errors.append(f"tool.schema_version "
                      f"{tool.get('schema_version')!r} does not "
                      f"match bundle schema_version "
                      f"{data.get('schema_version')!r}")
    return errors, warnings


def validate_bundle_detailed(data, root, require_complete=False):
    """Return (errors, computed, warnings). Computed maps gate ->
    formal verdict recomputed from evidence, timing, independence;
    warnings are non-fatal identity/version notices (legacy
    bundle, minor version difference, different tool build)."""
    errors = []
    warnings = []
    computed = {}
    if not isinstance(data, dict):
        return ["bundle top level must be a JSON object"], computed, \
            warnings
    schema = data.get("schema_version")
    schema_match = SCHEMA_RE.fullmatch(schema) \
        if isinstance(schema, str) else None
    if schema_match is None:
        errors.append(f"schema_version must be "
                      f"'checkpoint-gate/<major>.<minor>' (this "
                      f"validator: {SCHEMA_VERSION!r}), got "
                      f"{schema!r}")
    else:
        current_schema = SCHEMA_RE.fullmatch(SCHEMA_VERSION)
        if int(schema_match.group(1)) != int(current_schema.group(1)):
            errors.append(
                f"schema major version mismatch: bundle schema "
                f"{schema!r} (major {schema_match.group(1)}), this "
                f"validator speaks {SCHEMA_VERSION!r} (major "
                f"{current_schema.group(1)}); refusing to validate "
                f"across major versions, use a "
                f"major-{schema_match.group(1)} validator or "
                "re-create the bundle with this tool")
        elif schema != SCHEMA_VERSION:
            warnings.append(
                f"bundle schema {schema!r} differs from validator "
                f"schema {SCHEMA_VERSION!r} (same major); "
                "validating anyway")
    identity_errors, identity_warnings = _tool_identity_checks(data)
    errors += identity_errors
    warnings += identity_warnings
    if "tool" not in data and _ledger_errors(data):
        # No identity AND a broken ledger is a stripped/tampered
        # bundle, not a proven legacy one: drop the LEGACY notice,
        # the ledger error below is the verdict.
        warnings = [w for w in warnings
                    if not w.startswith("LEGACY")]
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
        return errors + ["checkpoints must be an array"], computed, \
            warnings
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
    errors += _ledger_errors(data)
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
    return errors, computed, warnings


def validate_bundle(data, root, require_complete=False):
    """Return (errors, computed); see validate_bundle_detailed
    for the warnings-carrying form."""
    errors, computed, _warnings = validate_bundle_detailed(
        data, root, require_complete=require_complete)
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
    data = new_bundle(args.author_session, args.audit_id)
    seal_ledger(data, "init", args.audit_id or "")
    _save_bundle(args.bundle, data)
    print(f"initialised {args.bundle}: CP-A..CP-D PENDING")
    print(format_tool_identity(data["tool"], label="bundle tool"))
    return 0


GATE_BEFORE_PHASE = {"plan": None, "setup": "CP-A", "core": "CP-B",
                     "deliverable": "CP-C"}


def _start_blocker(data, phase_name, root):
    """Why phase_name may not start yet, or None if it may."""
    gate = GATE_BEFORE_PHASE[phase_name]
    if gate is None:
        return None
    errors, computed = validate_bundle(data, root)
    if computed.get(gate) != "PASS":
        return (f"{gate} formal verdict computes to "
                f"{computed.get(gate)}; phase {phase_name} cannot "
                "start until the gate passes at phase time")
    if errors:
        return "bundle does not validate: " + "; ".join(errors)
    return None


def cmd_phase(args):
    root = Path(args.bundle).resolve().parent
    try:
        data = _load_bundle(args.bundle)
    except (OSError, ValueError) as exc:
        print(f"ERROR: cannot read bundle: {exc}")
        return 1
    blocker = _mutation_blocker(data)
    if blocker:
        print(f"ERROR: {blocker}")
        return 1
    if not isinstance(data.get("phases"), dict) \
            or not isinstance(data["phases"].get(args.phase), dict):
        print(f"ERROR: phases.{args.phase} missing or not an object")
        return 1
    phase = data["phases"][args.phase]
    field = "started_at" if args.start else "ended_at"
    if phase.get(field):
        print(f"ERROR: phases.{args.phase}.{field} already stamped "
              f"{phase[field]}; stamps are not rewritten")
        return 1
    if args.end and not phase.get("started_at"):
        print(f"ERROR: phases.{args.phase} has no started_at stamp")
        return 1
    if args.start:
        blocker = _start_blocker(data, args.phase, root)
        if blocker:
            print(f"ERROR: {blocker}")
            return 1
    phase[field] = _now()
    seal_ledger(data, "phase_start" if args.start else "phase_end",
                args.phase)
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
    blocker = _mutation_blocker(data)
    if blocker:
        print(f"ERROR: {blocker}")
        return 1
    entry = _gate_entry(data, args.gate)
    if entry is None:
        print(f"ERROR: no checkpoint entry for {args.gate}")
        return 1
    if data.get("handback_at"):
        print("ERROR: bundle already handed back; gate records are "
              "closed")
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
    seal_ledger(data, "record",
                f"{args.gate}:{entry['formal_verdict']}")
    _save_bundle(args.bundle, data)
    print(f"{args.gate}: content {args.content_verdict}, formal "
          f"{entry['formal_verdict']}"
          + ("" if not reasons else ": " + "; ".join(reasons)))
    return 0 if entry["formal_verdict"] == "PASS" \
        or args.content_verdict == "FAIL" else 1


def cmd_advance(args):
    root = Path(args.bundle).resolve().parent
    try:
        data = _load_bundle(args.bundle)
    except (OSError, ValueError) as exc:
        print(f"ERROR: cannot read bundle: {exc}")
        return 1
    blocker = _mutation_blocker(data)
    if blocker:
        print(f"ERROR: {blocker}")
        return 1
    if not isinstance(data.get("phases"), dict) \
            or not isinstance(data["phases"].get(args.to), dict):
        print(f"ERROR: phases.{args.to} missing or not an object")
        return 1
    phase = data["phases"][args.to]
    if phase.get("started_at"):
        print(f"ERROR: phases.{args.to} already started "
              f"{phase['started_at']}")
        return 1
    blocker = _start_blocker(data, args.to, root)
    if blocker:
        print(f"ERROR: advance refused: {blocker}")
        return 1
    phase["started_at"] = _now()
    seal_ledger(data, "advance", args.to)
    _save_bundle(args.bundle, data)
    print(f"advanced to {args.to} at {phase['started_at']}")
    return 0


def cmd_handback(args):
    try:
        data = _load_bundle(args.bundle)
    except (OSError, ValueError) as exc:
        print(f"ERROR: cannot read bundle: {exc}")
        return 1
    blocker = _mutation_blocker(data)
    if blocker:
        print(f"ERROR: {blocker}")
        return 1
    if data.get("handback_at"):
        print(f"ERROR: already handed back {data['handback_at']}")
        return 1
    entry = _gate_entry(data, "CP-D")
    if entry is None or entry.get("content_verdict") == "PENDING":
        print("ERROR: CP-D not recorded yet; handback needs a "
              "deliverable gate record, PASS or honest FAIL")
        return 1
    data["handback_at"] = _now()
    seal_ledger(data, "handback", entry.get("formal_verdict") or "")
    _save_bundle(args.bundle, data)
    print(f"handback_at = {data['handback_at']} "
          f"(CP-D formal {entry.get('formal_verdict')})")
    return 0


def cmd_validate(args):
    root = Path(args.root) if args.root \
        else Path(args.bundle).resolve().parent
    try:
        data = _load_bundle(args.bundle)
    except (OSError, ValueError) as exc:
        print(f"ERROR: cannot read bundle: {exc}")
        return 1
    print(format_tool_identity(tool_identity(),
                               label="validator tool"))
    print(format_tool_identity(
        data.get("tool") if isinstance(data, dict) else None,
        label="bundle tool",
        legacy=isinstance(data, dict) and "tool" not in data))
    errors, computed, warnings = validate_bundle_detailed(
        data, root, require_complete=args.require_complete)
    for w in warnings:
        print("WARNING:", w)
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
    p = sub.add_parser("advance")
    p.add_argument("bundle")
    p.add_argument("--to", required=True, choices=PHASES)
    p.set_defaults(func=cmd_advance)
    p = sub.add_parser("handback")
    p.add_argument("bundle")
    p.set_defaults(func=cmd_handback)
    args = parser.parse_args(argv)
    return args.func(args)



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

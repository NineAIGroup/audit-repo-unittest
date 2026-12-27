#!/usr/bin/env python3
"""auditctl state machine: persisted, idempotent, resumable (A4b).

The audit phases are, in order:

    init discover inventory baseline coverage mutate checkpoint
    score pack validate diff anchor

State lives in ``<state-dir>/audit-state.json``.  Design rules:

* History is append-only.  Every attempt (started, completed,
  failed, interrupted, not_implemented) is appended as an entry in
  a sha256 hash chain; existing entries are never rewritten.
* The whole file carries a ``state_hash`` over its canonical
  content, so a hand-edited state file is detected on load and
  refused (exit 2), never silently trusted.
* Saves are atomic (write temp file in the same directory, fsync,
  ``os.replace``), so a kill mid-save cannot tear the ledger.
* ``init`` and ``complete`` are idempotent: re-running them when
  the work is already recorded returns the recorded result and
  does not touch the file (no duplicate sealing).
* ``resume`` after an interruption marks a phase left ``running``
  as ``interrupted`` (appending to history, not editing it) and
  reports the earliest phase that is not done.  Re-running
  ``resume`` when nothing is running is a no-op.
* Transitions are ordered (NIN-904): ``begin`` refuses while an
  earlier phase is not done, and records the refused attempt.
* A phase with no implementation yet reports ``not_implemented``
  explicitly (exit 3) and records the failed attempt; it never
  pretends to have run.  External executors (adapters) drive a
  phase with ``begin`` / ``complete`` / ``fail``.

Stdlib only, no network.  Exit codes: 0 ok, 1 usage/state error,
2 tampered or corrupt state, 3 not_implemented.
"""
import argparse
import hashlib
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = "audit-state/1"
STATE_FILENAME = "audit-state.json"
PHASES = [
    "init", "discover", "inventory", "baseline", "coverage",
    "mutate", "checkpoint", "score", "pack", "validate",
    "diff", "anchor",
]
# Phases this module itself implements.  ``pack``/``checkpoint``
# are served by report_pack/checkpoint_gate through auditctl's
# gate/pack pass-through; the rest are driven by adapters via
# begin/complete, or report not_implemented via ``run``.
IMPLEMENTED = {"init"}


class StateError(Exception):
    """Usage or state-transition error (exit 1)."""


class TamperError(Exception):
    """State file corrupt or hand-edited (exit 2)."""


def _now():
    return datetime.now(timezone.utc).isoformat()


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def _sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _entry_hash(entry):
    body = {k: v for k, v in entry.items() if k != "hash"}
    return _sha256_text(_canonical(body))


def _state_hash(state):
    body = {k: v for k, v in state.items() if k != "state_hash"}
    return _sha256_text(_canonical(body))


def state_path(state_dir):
    return Path(state_dir) / STATE_FILENAME


def _append_history(state, phase, event, detail=None):
    history = state["history"]
    entry = {
        "seq": len(history) + 1,
        "at": _now(),
        "phase": phase,
        "event": event,
        "detail": detail or {},
        "prev_hash": history[-1]["hash"] if history else None,
    }
    entry["hash"] = _entry_hash(entry)
    history.append(entry)
    return entry


def _save(state_dir, state):
    state["state_hash"] = _state_hash(state)
    path = state_path(state_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    data = json.dumps(state, indent=2, sort_keys=True) + "\n"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
    return path


def verify(state):
    """Raise TamperError if the hash chain or state_hash breaks."""
    if not isinstance(state, dict) or state.get("schema") != SCHEMA:
        raise TamperError("state schema missing or unsupported")
    if state.get("state_hash") != _state_hash(state):
        raise TamperError(
            "state_hash mismatch: state file was hand-edited or "
            "corrupted; refusing to trust it")
    prev = None
    for i, entry in enumerate(state.get("history", []), start=1):
        if entry.get("seq") != i or entry.get("prev_hash") != prev:
            raise TamperError(f"history chain broken at seq {i}")
        if entry.get("hash") != _entry_hash(entry):
            raise TamperError(f"history entry seq {i} hash mismatch")
        prev = entry["hash"]
    return True


def load(state_dir):
    path = state_path(state_dir)
    if not path.is_file():
        raise StateError(
            f"no state at {path}; run `init --state-dir {state_dir}` first")
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise TamperError(f"state file is not valid JSON: {exc}")
    verify(state)
    return state


def init(state_dir):
    """Create state, or return the existing one unchanged."""
    path = state_path(state_dir)
    if path.is_file():
        state = load(state_dir)  # verifies; tamper raises
        return state, False
    state = {
        "schema": SCHEMA,
        "run_id": uuid.uuid4().hex,
        "created_at": _now(),
        "phases": {name: {"status": "pending"} for name in PHASES},
        "history": [],
    }
    state["phases"]["init"] = {"status": "done",
                               "completed_at": _now()}
    _append_history(state, "init", "completed",
                    {"run_id": state["run_id"]})
    _save(state_dir, state)
    return state, True


def _phase(state, name):
    if name not in PHASES:
        raise StateError(
            f"unknown phase {name!r}; phases: {', '.join(PHASES)}")
    return state["phases"][name]


def begin(state_dir, name):
    state = load(state_dir)
    phase = _phase(state, name)
    if phase["status"] == "done":
        return state, "already_done"
    if phase["status"] == "running":
        return state, "already_running"
    # NIN-904: the state machine owns transition order. A phase
    # may not begin while an earlier phase is not done; the
    # refused attempt is recorded, never silently allowed
    # (out-of-order advance was the seq1 gates-skipped shape).
    earlier = [p for p in PHASES[:PHASES.index(name)]
               if state["phases"][p]["status"] != "done"]
    if earlier:
        _append_history(state, name, "failed",
                        {"reason": "out-of-order begin refused; "
                                   "earlier phase(s) not done: "
                                   + ", ".join(earlier)})
        _save(state_dir, state)
        raise StateError(
            f"phase {name} cannot begin before "
            f"{', '.join(earlier)} is done "
            "(out-of-order begin refused and recorded)")
    phase["status"] = "running"
    phase["started_at"] = _now()
    phase.pop("failure", None)
    _append_history(state, name, "started")
    _save(state_dir, state)
    return state, "started"


def complete(state_dir, name, evidence=None, note=None):
    state = load(state_dir)
    phase = _phase(state, name)
    if phase["status"] == "done":
        # Idempotent: never re-seal, never rewrite history.
        return state, "already_done"
    if phase["status"] != "running":
        _append_history(state, name, "failed",
                        {"reason": "complete without begin",
                         "status": phase["status"]})
        _save(state_dir, state)
        raise StateError(
            f"phase {name} is {phase['status']}, not running; "
            "begin it first (failed attempt recorded)")
    detail = {}
    if evidence:
        ev = Path(evidence)
        if not ev.is_file():
            _append_history(state, name, "failed",
                            {"reason": f"evidence missing: {ev}"})
            _save(state_dir, state)
            raise StateError(f"evidence file missing: {ev}")
        detail["evidence"] = str(ev)
        detail["evidence_sha256"] = hashlib.sha256(
            ev.read_bytes()).hexdigest()
    if note:
        detail["note"] = note
    phase["status"] = "done"
    phase["completed_at"] = _now()
    phase.update({k: v for k, v in detail.items()})
    _append_history(state, name, "completed", detail)
    _save(state_dir, state)
    return state, "completed"


def fail(state_dir, name, reason):
    state = load(state_dir)
    phase = _phase(state, name)
    if phase["status"] == "done":
        raise StateError(f"phase {name} already done; cannot fail it")
    phase["status"] = "failed"
    phase["failure"] = reason
    _append_history(state, name, "failed", {"reason": reason})
    _save(state_dir, state)
    return state, "failed"


def run_phase(state_dir, name):
    """Run a phase this module owns; others are not_implemented.

    The failed attempt is recorded when state exists, so the
    ledger shows the phase was attempted and honestly refused.
    """
    if name not in PHASES:
        raise StateError(
            f"unknown phase {name!r}; phases: {', '.join(PHASES)}")
    if name == "init":
        state, created = init(state_dir)
        return state, "created" if created else "already_initialized"
    state = load(state_dir)
    phase = _phase(state, name)
    if phase["status"] == "done":
        return state, "already_done"
    _append_history(state, name, "not_implemented",
                    {"reason": "no implementation wired for this "
                               "phase yet; drive it with "
                               "begin/complete from an adapter"})
    phase["status"] = "failed"
    phase["failure"] = "not_implemented"
    _save(state_dir, state)
    return state, "not_implemented"


def resume(state_dir):
    """Mark interrupted (running) phases and report what is next.

    Idempotent: with nothing running, the file is not touched.
    History is appended to, never edited.
    """
    state = load(state_dir)
    interrupted = []
    for name in PHASES:
        phase = state["phases"][name]
        if phase["status"] == "running":
            phase["status"] = "failed"
            phase["failure"] = "interrupted"
            _append_history(state, name, "interrupted",
                            {"reason": "phase left running; "
                                       "previous attempt did not "
                                       "complete"})
            interrupted.append(name)
    if interrupted:
        _save(state_dir, state)
    next_phase = next(
        (n for n in PHASES
         if state["phases"][n]["status"] != "done"), None)
    return state, interrupted, next_phase


def status(state_dir):
    state = load(state_dir)
    return {
        "schema": state["schema"],
        "run_id": state["run_id"],
        "phases": {n: state["phases"][n]["status"] for n in PHASES},
        "next_phase": next(
            (n for n in PHASES
             if state["phases"][n]["status"] != "done"), None),
        "history_entries": len(state["history"]),
        "ledger_head": (state["history"][-1]["hash"]
                        if state["history"] else None),
    }


def _print(obj, as_json):
    if as_json:
        print(json.dumps(obj, indent=2, sort_keys=True))
    else:
        for key, value in obj.items():
            print(f"{key}: {value}")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(
        description="auditctl state machine (A4b)")
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, help_text):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--state-dir", default=".audit-state")
        p.add_argument("--json", action="store_true")
        return p

    add("init", "create state (idempotent)")
    add("status", "show phase statuses and ledger head")
    add("resume", "mark interrupted phases, report next phase")
    for name in ("begin", "complete", "fail", "run"):
        p = add(name, f"{name} a phase")
        p.add_argument("phase", choices=PHASES)
        if name == "complete":
            p.add_argument("--evidence", default=None)
            p.add_argument("--note", default=None)
        if name == "fail":
            p.add_argument("--reason", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            state, created = init(args.state_dir)
            _print({"result": "created" if created
                    else "already_initialized",
                    "run_id": state["run_id"],
                    "state": str(state_path(args.state_dir))},
                   args.json)
            return 0
        if args.command == "status":
            _print(status(args.state_dir), args.json)
            return 0
        if args.command == "resume":
            state, interrupted, next_phase = resume(args.state_dir)
            _print({"interrupted": interrupted,
                    "next_phase": next_phase,
                    "run_id": state["run_id"]}, args.json)
            return 0
        if args.command == "begin":
            _, result = begin(args.state_dir, args.phase)
            _print({"phase": args.phase, "result": result}, args.json)
            return 0
        if args.command == "complete":
            _, result = complete(args.state_dir, args.phase,
                                 evidence=args.evidence,
                                 note=args.note)
            _print({"phase": args.phase, "result": result}, args.json)
            return 0
        if args.command == "fail":
            _, result = fail(args.state_dir, args.phase, args.reason)
            _print({"phase": args.phase, "result": result}, args.json)
            return 0
        if args.command == "run":
            _, result = run_phase(args.state_dir, args.phase)
            _print({"phase": args.phase, "result": result}, args.json)
            return 3 if result == "not_implemented" else 0
    except TamperError as exc:
        print(f"tamper/corruption detected: {exc}", file=sys.stderr)
        return 2
    except StateError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 1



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

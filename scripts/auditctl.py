#!/usr/bin/env python3
"""auditctl: one entry point wrapping the audit toolkit scripts.

A4a skeleton (NIN-879): wrap, do not rewrite. `gate` and `pack`
pass through to checkpoint_gate.py / report_pack.py unchanged.
The new behaviour is `preflight`, which refuses to let an audit
phase start when a known historical failure mode is present:

1. reviewer session unregistered (missing/malformed) or equal to
   the author session (seq1: gates skipped / no reviewer);
2. runtime version differs from the declared target, unless an
   explicit waiver text is recorded in the fingerprint;
3. environment carries undeclared secret-like variables
   (*_KEY / *_SECRET / *_TOKEN) outside a narrow allowlist
   (seq2: fake MCP_API_KEY in env). Names only are reported,
   never values;
4. audit working tree is dirty, or the original repo path given
   is writable (audits run on a clean clone, never the original);
5. an evidence path is still being appended to (size/mtime move
   across a sampling window; seq2: sealing a live file). With
   --snapshot-dir the evidence is snapshot-copied first and the
   sealed copy's sha256 is recorded instead.

Exit 0 only when every check passes (or is explicitly waived).
An environment fingerprint (JSON) is always printed so a run can
prove which environment it started in. Stdlib only, no network.

Usage:
  auditctl.py preflight --author-session sha256:<12hex>
      --reviewer-session sha256:<12hex> --target-python 3.11
      --repo DIR [--original-repo DIR]
      [--allow-env NAME ...] [--runtime-waiver TEXT]
      [--evidence PATH ...] [--snapshot-dir DIR] [--json]
  auditctl.py gate <checkpoint_gate.py args...>
  auditctl.py pack <report_pack.py args...>
  auditctl.py adapter <audit_adapter.py args...>
  auditctl.py pytest-adapter <audit_pytest_adapter.py args...>
  auditctl.py discover <audit_discover.py args...>
  auditctl.py coverage-gate <coverage_gate.py args...>
  auditctl.py self-audit <self_audit_pack.py args...>
  auditctl.py [--json] <command> ...

Unified contract (NIN-904, docs/auditctl-contract.md): exit 0 ok,
1 check/validation FAIL, 2 usage or tampered/corrupt state,
3 not_implemented / wrapped module absent. With the global
``--json`` flag before the command, every command prints one JSON
envelope {"command", "ok", "exit_code", "result", "stderr"} where
result is the wrapped command's parsed JSON when it emits JSON,
else its stdout text. Without --json, wrapped output and exit
codes pass through unchanged (backward compatible). Wrapped
scripts warn on direct invocation bypassing preflight; auditctl
sets AUDITCTL_WRAPPED=1 for the commands it runs.
"""
import argparse
import contextlib
import hashlib
import io
import json
import os
import platform
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import checkpoint_gate
import report_pack

SESSION_RE = re.compile(r"sha256:[0-9a-f]{12}")
SECRET_NAME_RE = re.compile(r"(^|_)(KEY|SECRET|TOKEN)$")
TARGET_RE = re.compile(r"(\d+)\.(\d+)")


def _check(name, status, detail):
    return {"name": name, "status": status, "detail": detail}


def _git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True, text=True, timeout=30)


def check_reviewer(author, reviewer):
    if not author or not SESSION_RE.fullmatch(author):
        return _check("reviewer", "FAIL",
                      "author session missing or not sha256:<12hex>")
    if not reviewer or not SESSION_RE.fullmatch(reviewer):
        return _check("reviewer", "FAIL",
                      "reviewer session unregistered "
                      "(missing or not sha256:<12hex>)")
    if reviewer == author:
        return _check("reviewer", "FAIL",
                      "reviewer session equals author session "
                      "(self-review)")
    return _check("reviewer", "PASS",
                  "reviewer registered and distinct from author")


def check_runtime(target, waiver, current=None):
    current = current or sys.version_info[:2]
    match = TARGET_RE.fullmatch(target or "")
    if not match:
        return _check("runtime", "FAIL",
                      f"declared target python {target!r} is not X.Y")
    declared = (int(match.group(1)), int(match.group(2)))
    if tuple(current) == declared:
        return _check("runtime", "PASS",
                      f"python {current[0]}.{current[1]} matches "
                      f"declared target {target}")
    if waiver:
        return _check("runtime", "WAIVED",
                      f"python {current[0]}.{current[1]} != declared "
                      f"target {target}; waiver recorded: {waiver}")
    return _check("runtime", "FAIL",
                  f"python {current[0]}.{current[1]} != declared "
                  f"target {target} and no waiver recorded")


def check_secret_env(environ, allowlist):
    allowed = set(allowlist or [])
    found = sorted(name for name in environ
                   if SECRET_NAME_RE.search(name)
                   and name not in allowed)
    if found:
        return _check("secret-env", "FAIL",
                      "undeclared secret-like env vars present "
                      "(names only): " + ", ".join(found))
    return _check("secret-env", "PASS",
                  "no undeclared *_KEY/*_SECRET/*_TOKEN env vars")


def check_repo(repo, original_repo):
    repo = Path(repo)
    if not repo.is_dir():
        return _check("repo", "FAIL", f"repo {repo} is not a directory"), None
    status = _git(repo, "status", "--porcelain")
    if status.returncode != 0:
        return _check("repo", "FAIL",
                      f"repo {repo} is not a git working tree"), None
    dirty = [ln for ln in status.stdout.splitlines() if ln.strip()]
    head = _git(repo, "rev-parse", "HEAD")
    head_sha = head.stdout.strip() if head.returncode == 0 else None
    if dirty:
        return _check("repo", "FAIL",
                      f"working tree dirty ({len(dirty)} path(s)); "
                      "audit a clean clone"), head_sha
    if original_repo:
        original = Path(original_repo)
        if not original.exists():
            return _check("repo", "FAIL",
                          f"original repo {original} does not exist"), head_sha
        # Permission bits, not os.access: access() can report a
        # 0555 tree writable under ACLs/capabilities, while the
        # declared intent "original is read-only" is the mode.
        if original.stat().st_mode & 0o222:
            return _check("repo", "FAIL",
                          f"original repo {original} is writable; "
                          "audit a read-only snapshot/clone"), head_sha
    return _check("repo", "PASS",
                  "working tree clean"
                  + ("; original repo not writable" if original_repo
                     else "")), head_sha


def _sample(path):
    st = path.stat()
    return (st.st_size, st.st_mtime_ns)


def check_evidence(paths, snapshot_dir, window=0.2, sleep=time.sleep):
    """Return (check, snapshots). Appending evidence fails unless
    snapshot-copied into snapshot_dir (sealed copy + sha256)."""
    snapshots = []
    for raw in paths or []:
        path = Path(raw)
        if path.is_symlink() or not path.is_file():
            return _check("evidence", "FAIL",
                          f"evidence {path} missing, not a regular "
                          "file, or a symlink"), snapshots
        before = _sample(path)
        sleep(window)
        appending = _sample(path) != before
        if appending and not snapshot_dir:
            return _check("evidence", "FAIL",
                          f"evidence {path} still being appended "
                          "(size/mtime moved); snapshot-copy it "
                          "first with --snapshot-dir"), snapshots
        if snapshot_dir:
            dest_dir = Path(snapshot_dir)
            dest_dir.mkdir(parents=True, exist_ok=True)
            data = path.read_bytes()
            dest = dest_dir / path.name
            dest.write_bytes(data)
            snapshots.append({
                "source": str(path),
                "snapshot": str(dest),
                "sha256": hashlib.sha256(data).hexdigest(),
                "bytes": len(data),
                "was_appending": appending,
            })
    appending = sum(1 for s in snapshots if s["was_appending"])
    detail = f"{len(paths or [])} evidence path(s) checked"
    if snapshots:
        detail += f"; {len(snapshots)} snapshot-copied and hashed"
    if appending:
        detail += f" ({appending} was appending; sealed copy used)"
    return _check("evidence", "PASS", detail), snapshots


def run_preflight(config, environ=None, sleep=time.sleep):
    """config keys: author_session, reviewer_session, target_python,
    runtime_waiver, allow_env, repo, original_repo, evidence,
    snapshot_dir, append_window. Returns (ok, fingerprint)."""
    environ = os.environ if environ is None else environ
    checks = [
        check_reviewer(config.get("author_session"),
                       config.get("reviewer_session")),
        check_runtime(config.get("target_python"),
                      config.get("runtime_waiver")),
        check_secret_env(environ, config.get("allow_env")),
    ]
    repo_check, head_sha = check_repo(config.get("repo") or ".",
                                      config.get("original_repo"))
    checks.append(repo_check)
    evidence_check, snapshots = check_evidence(
        config.get("evidence"), config.get("snapshot_dir"),
        window=config.get("append_window", 0.2), sleep=sleep)
    checks.append(evidence_check)
    ok = all(c["status"] in ("PASS", "WAIVED") for c in checks)
    fingerprint = {
        "tool": "auditctl preflight (NIN-879 A4a)",
        "at": datetime.now(timezone.utc).isoformat(),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "repo_head": head_sha,
        "author_session": config.get("author_session"),
        "reviewer_session": config.get("reviewer_session"),
        "declared_target_python": config.get("target_python"),
        "runtime_waiver": config.get("runtime_waiver"),
        "allow_env": sorted(config.get("allow_env") or []),
        "evidence_snapshots": snapshots,
        "checks": checks,
        "result": "PASS" if ok else "FAIL",
    }
    return ok, fingerprint


def cmd_preflight(args):
    config = {
        "author_session": args.author_session,
        "reviewer_session": args.reviewer_session,
        "target_python": args.target_python,
        "runtime_waiver": args.runtime_waiver,
        "allow_env": args.allow_env,
        "repo": args.repo,
        "original_repo": args.original_repo,
        "evidence": args.evidence,
        "snapshot_dir": args.snapshot_dir,
        "append_window": args.append_window,
    }
    ok, fingerprint = run_preflight(config)
    if getattr(args, "receipt", None):
        # Persist the fingerprint as preflight evidence a later
        # phase/reviewer can check (NIN-904).
        Path(args.receipt).write_text(
            json.dumps(fingerprint, indent=2, sort_keys=True)
            + "\n")
    if args.json:
        print(json.dumps(fingerprint, indent=2, sort_keys=True))
    else:
        for check in fingerprint["checks"]:
            print(f"{check['status']:6} {check['name']}: "
                  f"{check['detail']}")
        print("environment fingerprint:")
        print(json.dumps(fingerprint, indent=2, sort_keys=True))
        print("preflight:", fingerprint["result"])
    return 0 if ok else 1


STATE_COMMANDS = ("init", "status", "resume", "begin",
                  "complete", "fail")
# Phase commands owned by the state machine (A4b).  ``pack``
# keeps its report_pack pass-through below; ``discover`` and
# ``adapter`` delegate to their modules when those are present
# (A10/A5a, merged after A4b) and otherwise report
# not_implemented honestly instead of pretending to run.
STATE_PHASES = ("discover", "inventory", "baseline", "coverage",
                "mutate", "checkpoint", "score", "validate",
                "diff", "anchor")


def _delegate(module_name, argv):
    """Run an optional sibling module, or report not_implemented."""
    try:
        module = __import__(module_name)
    except ImportError:
        print(f"not_implemented: {module_name} is not present "
              "in this checkout yet", file=sys.stderr)
        return 3
    return module.main(argv)


# Commands delegated to a sibling module: auditctl name -> module.
DELEGATES = {
    "discover": "audit_discover",
    "adapter": "audit_adapter",
    "pytest-adapter": "audit_pytest_adapter",
    "coverage-gate": "coverage_gate",
    "self-audit": "self_audit_pack",
}
# Wrapped commands that accept their own --json; the global
# envelope flag injects it so result is structured JSON.
_JSON_INJECT = {"preflight", "discover"} | set(STATE_COMMANDS) \
    | set(STATE_PHASES)


def _dispatch(argv):
    """Run one auditctl command; returns its exit code."""
    os.environ["AUDITCTL_WRAPPED"] = "1"
    if argv and argv[0] == "gate":
        return checkpoint_gate.main(argv[1:])
    if argv and argv[0] == "pack":
        return report_pack.main(argv[1:])
    if argv and argv[0] in STATE_COMMANDS:
        import audit_state
        return audit_state.main(argv)
    if argv and argv[0] in DELEGATES:
        return _delegate(DELEGATES[argv[0]], argv[1:])
    if argv and argv[0] in STATE_PHASES:
        # A bare phase name runs through the state machine,
        # which records the attempt and reports
        # not_implemented until an adapter drives the phase
        # with begin/complete.
        import audit_state
        return audit_state.main(["run", argv[0]] + argv[1:])
    return _preflight_main(argv)


def _run_envelope(argv):
    """Global --json: one envelope, unified exit codes (NIN-904).

    Wrapped stdout that parses as JSON becomes ``result``;
    otherwise result is the stdout text. Argparse SystemExit
    (usage error 2, --help 0) is converted, never propagated.
    Exit codes outside 0/1/2/3 map to 1 with the raw code kept
    in ``raw_exit_code``.
    """
    command = argv[0] if argv else None
    run_argv = list(argv)
    if command in _JSON_INJECT and "--json" not in run_argv:
        run_argv.append("--json")
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = _dispatch(run_argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 2
    stdout = out.getvalue()
    try:
        result = json.loads(stdout)
    except ValueError:
        result = stdout
    envelope = {"command": command, "ok": code == 0,
                "exit_code": code if code in (0, 1, 2, 3) else 1,
                "result": result, "stderr": err.getvalue()}
    if envelope["exit_code"] != code:
        envelope["raw_exit_code"] = code
    print(json.dumps(envelope, indent=2, sort_keys=True))
    return envelope["exit_code"]


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "--json":
        return _run_envelope(argv[1:])
    return _dispatch(argv)


def _preflight_main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("preflight",
                       help="fail-closed checks before a phase starts")
    p.add_argument("--author-session", required=True)
    p.add_argument("--reviewer-session", default=None,
                   help="registered reviewer session; missing fails")
    p.add_argument("--target-python", required=True,
                   help="declared runtime target, X.Y")
    p.add_argument("--runtime-waiver", default=None,
                   help="explicit waiver text if runtime differs")
    p.add_argument("--allow-env", action="append", default=[],
                   help="declared secret-like env var name (repeat)")
    p.add_argument("--repo", default=".",
                   help="audit clone working tree (must be clean)")
    p.add_argument("--original-repo", default=None,
                   help="original repo path; writable fails")
    p.add_argument("--evidence", action="append", default=[],
                   help="evidence file to seal (repeat)")
    p.add_argument("--snapshot-dir", default=None,
                   help="snapshot-copy evidence here before sealing")
    p.add_argument("--append-window", type=float, default=0.2,
                   help="seconds between append samples")
    p.add_argument("--json", action="store_true")
    p.add_argument("--receipt", default=None, metavar="FILE",
                   help="also write the fingerprint JSON here "
                        "as preflight evidence")
    p.set_defaults(func=cmd_preflight)
    sub.add_parser("gate", help="pass through to checkpoint_gate.py")
    sub.add_parser("pack", help="pass through to report_pack.py")
    for name, module_name in sorted(DELEGATES.items()):
        sub.add_parser(name,
                       help=f"pass through to {module_name}.py")
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

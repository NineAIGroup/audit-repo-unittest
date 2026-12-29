#!/usr/bin/env python3
"""Generic mutation runner for the unit test audit toolkit.

Requires Python 3.8+. No Python? Do mutations manually: back up the file,
apply one change, run the tests, record killed/survived, restore, diff.

Reads a JSON config (see templates/mutation-config.example.json), applies
one exact-text mutation at a time inside a sandbox copy, runs the test
command, records the verdict, and restores the file before the next
mutation. The runner itself only modifies the target file inside the
sandbox and writes logs under log_dir (which may be outside the sandbox).
It does not isolate the test command: that is an arbitrary argv from the
config and can touch anything the user can. Isolation comes from the
sandbox copy, the env you set, and inspecting what the tests do, not
from this runner. Without a configured ``log_dir``, logs default to
``<sandbox parent>/<sandbox-path-key>/mutation-logs`` (see
scripts/temp_sandbox.py) so concurrent audits whose sandboxes share
a parent folder do not collide in one fixed ``mutation-logs``.

Verdicts:
  SURVIVED     test command exited 0 with the behaviour broken
  KILLED       test command failed and the output shows test failures
  INFRA-ERROR  test command failed without test-failure markers, or the
               baseline sanity run failed. Not evidence about tests.
  TIMEOUT      test command exceeded timeout_seconds. Row is recorded and
               the runner continues with the next mutation.

Before any mutation the runner does a baseline sanity run of the test
command on unmutated code. If that fails, every mutation verdict would be
meaningless, so it records INFRA-ERROR and stops.

Environment: credential-looking variables (names containing KEY, TOKEN,
SECRET, PASSWORD, PASSWD, AUTH, CREDENTIAL, SESSION, COOKIE) are stripped
by default so real credentials do not leak into the test process. Name
exceptions in "allow_env". "env" in the config sets explicit values such
as an isolated HOME. This is name-based stripping, not an allowlist:
other variables pass through, so check what your tests read.

Bytecode protections are on by default: PYTHONDONTWRITEBYTECODE=1 and a fresh PYTHONPYCACHEPREFIX created once per invocation override inherited values, while config env still wins over both. This stops stale bytecode from masking an equal-size mutant. Equal-size mutants also emit a WARN line (see warnings.txt in log_dir). Optional config key test_exclude_paths appends --ignore entries for pytest commands.

Timeout kills the test command process; grandchildren it spawned may
survive. Check for stray processes after a TIMEOUT row.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from temp_sandbox import project_path_key

FAIL_MARKERS = re.compile(
    r"(^\s*[×✗]\s)|(\bFAIL\b)|(\bFAILED\b)|(\bfailing\b)|"
    r"(\bAssertionError\b)|(\btests? failed\b)|(\bfailures?[:=]\s*[1-9])",
    re.M | re.I,
)
SECRET_HINTS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "PASSWD", "AUTH",
                "CREDENTIAL", "SESSION", "COOKIE")


def resolve_log_dir(cfg, sandbox):
    """Explicit ``log_dir`` is used exactly as configured.

    Without one, the default is
    ``<sandbox parent>/<sandbox-path-key>/mutation-logs`` so two
    sandboxes sharing a parent folder (e.g. both under one temp
    root) no longer write into the same fixed ``mutation-logs``
    folder when audited concurrently (NIN-922).
    """
    explicit = cfg.get("log_dir")
    if explicit:
        return Path(explicit)
    sandbox = Path(sandbox)
    return sandbox.parent / project_path_key(sandbox) / "mutation-logs"


def build_env(cfg, fresh_pycache_prefix=None):
    env = dict(os.environ)
    allow = set(cfg.get("allow_env", []))
    for key in list(env):
        if key in allow:
            continue
        if any(hint in key.upper() for hint in SECRET_HINTS):
            env.pop(key)
        elif any(key.startswith(p) for p in cfg.get("unset_env_prefixes", [])):
            env.pop(key)
    cfg_env = cfg.get("env", {})
    if "PYTHONDONTWRITEBYTECODE" not in cfg_env:
        env["PYTHONDONTWRITEBYTECODE"] = "1"
    if fresh_pycache_prefix and "PYTHONPYCACHEPREFIX" not in cfg_env:
        env["PYTHONPYCACHEPREFIX"] = fresh_pycache_prefix
    env.update(cfg_env)
    return env


def prototype_warnings(sandbox, command, exclude_paths):
    """Warn about prototype tests that could contaminate scoring.

    Two checks, both against the original config command (never the
    effective command with appended --ignore entries, which would
    false-positive on the intended exclusion workflow):
    - prototype test files collected from the sandbox that are not
      covered by test_exclude_paths (an unrelated exclusion must not
      silence this scan);
    - the test command itself naming a prototype-like path that is
      not excluded.
    """
    if not any("pytest" in part for part in command):
        return []
    excluded = []
    for entry in exclude_paths or []:
        path = Path(entry)
        if path.is_absolute():
            try:
                path = path.relative_to(sandbox)
            except ValueError:
                continue
        excluded.append(path)

    def is_excluded(rel_path):
        return any(rel_path == ex or ex in rel_path.parents
                   for ex in excluded)

    warnings = []
    hits = []
    for pattern in ("test_*prototype*.py", "*prototype*test*.py"):
        for hit in sandbox.rglob(pattern):
            if any(part in hit.parts
                   for part in (".venv", "node_modules", "__pycache__")):
                continue
            rel = hit.relative_to(sandbox)
            if not is_excluded(rel):
                hits.append(rel)
    if hits:
        warnings.append(
            "collected prototype test files not covered by "
            "test_exclude_paths: "
            + ", ".join(str(h) for h in sorted(hits)[:5]))
    named = []
    for part in command:
        if "prototype" not in part or part.startswith("--ignore"):
            continue
        candidate = Path(part.split("::")[0])
        if candidate.is_absolute():
            try:
                candidate = candidate.relative_to(sandbox)
            except ValueError:
                pass
        if not is_excluded(candidate):
            named.append(part)
    if named:
        warnings.append(
            "test command names a prototype-like path; scoring may be "
            "contaminated by prototype tests")
    return warnings


def run_command(command, sandbox, env, timeout_seconds=600):
    start = time.time()
    try:
        proc = subprocess.run(command, cwd=sandbox, env=env,
                              capture_output=True, text=True,
                              timeout=timeout_seconds)
        return proc.returncode, proc.stdout + proc.stderr, round(time.time() - start, 1), False
    except OSError as exc:
        # Binary not found, not executable, cwd gone: infra, not a test
        # failure. Return a marker the verdict logic maps to INFRA-ERROR.
        return None, f"INFRA-ERROR: cannot run test command: {exc}\n", round(time.time() - start, 1), False
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout or ""
        err = exc.stderr or ""
        if isinstance(out, bytes):
            out = out.decode(errors="replace")
        if isinstance(err, bytes):
            err = err.decode(errors="replace")
        return None, out + err, round(time.time() - start, 1), True


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: mutation_runner.py <config.json>", file=sys.stderr)
        return 2
    cfg = json.loads(Path(sys.argv[1]).read_text())
    sandbox = Path(cfg["sandbox"]).resolve()
    if not sandbox.is_dir():
        print(f"sandbox not found: {sandbox}", file=sys.stderr)
        return 2
    log_dir = resolve_log_dir(cfg, sandbox)
    log_dir.mkdir(parents=True, exist_ok=True)
    fresh_pycache_prefix = tempfile.mkdtemp(prefix="mutation-pycache-")
    warnings_path = log_dir / "warnings.txt"
    warnings_path.write_text("")
    def warn(message):
        print(f"WARN: {message}")
        with open(warnings_path, "a") as wh:
            wh.write(message + chr(10))
    env = build_env(cfg, fresh_pycache_prefix)
    header = "id\tbehaviour\tmutation\tresult\texit\tseconds\tcommand\tfailing_tests\n"

    def write_summary(rows):
        with open(log_dir / "summary.tsv", "w") as fh:
            fh.write(header)
            for row in rows:
                fh.write("\t".join(str(c).replace("\t", " ") for c in row) + "\n")

    effective_command = list(cfg["command"])
    exclude_paths = cfg.get("test_exclude_paths") or []
    is_pytest = any("pytest" in part for part in effective_command)
    if exclude_paths and is_pytest:
        effective_command += [f"--ignore={p}" for p in exclude_paths]
    for message in prototype_warnings(sandbox, cfg["command"],
                                      exclude_paths):
        warn(message)
    code, log, secs, timed_out = run_command(effective_command, sandbox, env, cfg.get("timeout_seconds", 600))
    (log_dir / "baseline-sanity.log").write_text(log)
    if timed_out or code != 0:
        print(f"BASELINE INFRA-ERROR exit={code} timeout={timed_out}; "
              "fix the test command or sandbox first", file=sys.stderr)
        write_summary([["baseline", "unmutated sanity run", "none",
                        "INFRA-ERROR", code, secs,
                        " ".join(effective_command), ""]])
        return 1
    print(f"baseline sanity ok ({secs}s)")

    rows = []
    for mut in cfg["mutations"]:
        target = (sandbox / mut["file"]).resolve()
        if sandbox not in target.parents and target != sandbox:
            print(f"{mut['id']}: file escapes sandbox, refusing", file=sys.stderr)
            write_summary(rows)
            return 2
        original = target.read_text()
        count = original.count(mut["old"])
        if count != 1:
            print(f"{mut['id']}: pattern occurs {count} times in "
                  f"{mut['file']}, need exactly 1", file=sys.stderr)
            rows.append([mut["id"], mut.get("behaviour", ""),
                         mut.get("mutation", ""), "INFRA-ERROR", "", "",
                         " ".join(effective_command),
                         f"pattern count {count}"])
            write_summary(rows)
            continue
        mutated = original.replace(mut["old"], mut["new"])
        if len(mutated.encode("utf-8")) == len(original.encode("utf-8")):
            warn(f"{mut['id']}: equal-size mutant, file byte length unchanged; stale bytecode could mask execution if protections were off")
        target.write_text(mutated)
        try:
            code, log, secs, timed_out = run_command(effective_command, sandbox, env, cfg.get("timeout_seconds", 600))
        finally:
            target.write_text(original)
        (log_dir / f"{mut['id']}.log").write_text(log)
        if timed_out:
            verdict = "TIMEOUT"
        elif code is None:
            verdict = "INFRA-ERROR"
        elif code == 0:
            verdict = "SURVIVED"
        elif FAIL_MARKERS.search(log):
            verdict = "KILLED"
        else:
            verdict = "INFRA-ERROR"
        failed = re.findall(r"^\s*[×✗]\s*(.+)$", log, re.M)
        rows.append([mut["id"], mut.get("behaviour", ""),
                     mut.get("mutation", mut["file"] + ": " + mut["old"][:60]),
                     verdict, code, secs, " ".join(effective_command),
                     "; ".join(f.strip() for f in failed)])
        print(f"{mut['id']}\t{verdict}\texit={code}\t{secs}s")
        for name in failed:
            print(f"    failed: {name.strip()}")
        write_summary(rows)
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

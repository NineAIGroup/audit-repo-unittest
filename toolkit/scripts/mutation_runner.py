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
from this runner.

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

Timeout kills the test command process; grandchildren it spawned may
survive. Check for stray processes after a TIMEOUT row.
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

FAIL_MARKERS = re.compile(
    r"(^\s*[×✗]\s)|(\bFAIL\b)|(\bFAILED\b)|(\bfailing\b)|"
    r"(\bAssertionError\b)|(\btests? failed\b)|(\bfailures?[:=]\s*[1-9])",
    re.M | re.I,
)
SECRET_HINTS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "PASSWD", "AUTH",
                "CREDENTIAL", "SESSION", "COOKIE")


def build_env(cfg):
    env = dict(os.environ)
    allow = set(cfg.get("allow_env", []))
    for key in list(env):
        if key in allow:
            continue
        if any(hint in key.upper() for hint in SECRET_HINTS):
            env.pop(key)
        elif any(key.startswith(p) for p in cfg.get("unset_env_prefixes", [])):
            env.pop(key)
    env.update(cfg.get("env", {}))
    return env


def run_command(cfg, sandbox, env):
    start = time.time()
    try:
        proc = subprocess.run(cfg["command"], cwd=sandbox, env=env,
                              capture_output=True, text=True,
                              timeout=cfg.get("timeout_seconds", 600))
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
    log_dir = Path(cfg.get("log_dir", sandbox.parent / "mutation-logs"))
    log_dir.mkdir(parents=True, exist_ok=True)
    env = build_env(cfg)
    header = "id\tbehaviour\tmutation\tresult\texit\tseconds\tcommand\tfailing_tests\n"

    def write_summary(rows):
        with open(log_dir / "summary.tsv", "w") as fh:
            fh.write(header)
            for row in rows:
                fh.write("\t".join(str(c).replace("\t", " ") for c in row) + "\n")

    code, log, secs, timed_out = run_command(cfg, sandbox, env)
    (log_dir / "baseline-sanity.log").write_text(log)
    if timed_out or code != 0:
        print(f"BASELINE INFRA-ERROR exit={code} timeout={timed_out}; "
              "fix the test command or sandbox first", file=sys.stderr)
        write_summary([["baseline", "unmutated sanity run", "none",
                        "INFRA-ERROR", code, secs,
                        " ".join(cfg["command"]), ""]])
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
                         " ".join(cfg["command"]),
                         f"pattern count {count}"])
            write_summary(rows)
            continue
        target.write_text(original.replace(mut["old"], mut["new"]))
        try:
            code, log, secs, timed_out = run_command(cfg, sandbox, env)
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
                     verdict, code, secs, " ".join(cfg["command"]),
                     "; ".join(f.strip() for f in failed)])
        print(f"{mut['id']}\t{verdict}\texit={code}\t{secs}s")
        for name in failed:
            print(f"    failed: {name.strip()}")
        write_summary(rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())

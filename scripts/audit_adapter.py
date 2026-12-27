#!/usr/bin/env python3
"""audit.yaml Test Command Contract + generic adapter (A5a).

A repo declares how its tests run in ``audit.yaml``; the generic
adapter runs those commands and records standardised evidence.
It never invents numbers: counts come only from a declared
parser (JUnit XML / TAP / JSON lines / regex); when parsing
fails the record keeps pass/fail from the exit code, sets
``counts: null`` and ``confidence: "low"``.

audit.yaml contract (see docs/audit-yaml-contract.md):

    version: 1
    working_dir: .                # relative to the config file
    timeout: 600                  # seconds, per command
    env_allowlist: [PATH, LANG]   # only these env vars pass through
    setup:   {command: [...]}     # optional
    test:    {command: [...]}     # required
    list_tests: {command: [...]}  # optional, one test per line
    coverage:                     # optional
      command: [...]
      artifact: coverage.json
      format: coverage-json
    counts:                       # optional
      format: tap                 # junit|tap|jsonlines|regex|none
      source: stdout              # stdout|stderr|<artifact path>
      pattern: "..."              # regex only, named groups
    artifacts: [results.tap]      # hashed into the evidence

Commands are argv lists (no shell) or strings (shlex-split).
The YAML reader is a deliberately small stdlib subset (nested
mappings, scalar lists, lists of mappings, inline lists,
quoted/plain scalars); anchors, block scalars and tabs are
rejected loudly rather than misparsed.

Evidence record per command: command, cwd, env fingerprint
(sha256 over allowlisted names+values; values never recorded),
exit code, duration, parsed counts or null, confidence, and
artifact hashes.  ``pack`` writes evidence.json + manifest.json
(sha256 per file); ``validate`` recomputes the hashes.

Exit codes: 0 ok, 1 command/config/validation failure.
"""
import argparse
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = "audit-evidence/1"
COUNT_FORMATS = ("junit", "tap", "jsonlines", "regex", "none")


class ConfigError(Exception):
    pass


# --- minimal YAML subset -------------------------------------------

def _strip_comment(text):
    in_single = in_double = False
    for i, ch in enumerate(text):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if i == 0 or text[i - 1] in " \t":
                return text[:i].rstrip()
    return text


def _scalar(text):
    text = text.strip()
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        if not inner:
            return []
        return [_scalar(part) for part in inner.split(",")]
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1]
    if text in ("true", "True"):
        return True
    if text in ("false", "False"):
        return False
    if text in ("null", "~", ""):
        return None
    try:
        return int(text)
    except ValueError:
        return text


def _is_mapping_entry(text):
    return bool(re.match(r"^[A-Za-z0-9_-]+:(\s|$)", text))


def _split_entry(text, lineno):
    match = re.match(r"^([A-Za-z0-9_-]+):(?:\s+(.*))?$", text)
    if not match:
        raise ConfigError(f"line {lineno}: cannot parse {text!r}")
    return match.group(1), (match.group(2) or "").strip()


def _parse_block(lines, i, indent):
    if lines[i][1].startswith("- ") or lines[i][1] == "-":
        return _parse_list(lines, i, indent)
    return _parse_mapping(lines, i, indent)


def _parse_mapping(lines, i, indent, first=None):
    result = {}
    pending = first  # (text, lineno) already consumed from a list item
    while True:
        if pending is not None:
            text, lineno = pending
            pending = None
        elif i < len(lines) and lines[i][0] == indent \
                and not lines[i][1].startswith("- "):
            text, lineno = lines[i][1], lines[i][2]
            i += 1
        else:
            break
        key, value = _split_entry(text, lineno)
        if key in result:
            raise ConfigError(f"line {lineno}: duplicate key {key!r}")
        if value:
            if value[0] in "|>&*":
                raise ConfigError(
                    f"line {lineno}: YAML anchors/block scalars "
                    "are not supported by the audit.yaml subset")
            result[key] = _scalar(value)
        elif i < len(lines) and lines[i][0] > indent:
            result[key], i = _parse_block(lines, i, lines[i][0])
        else:
            result[key] = None
    return result, i


def _parse_list(lines, i, indent):
    result = []
    while i < len(lines) and lines[i][0] == indent \
            and (lines[i][1].startswith("- ") or lines[i][1] == "-"):
        text, lineno = lines[i][1], lines[i][2]
        rest = text[1:].strip()
        i += 1
        if not rest:
            if i < len(lines) and lines[i][0] > indent:
                item, i = _parse_block(lines, i, lines[i][0])
                result.append(item)
            else:
                result.append(None)
        elif _is_mapping_entry(rest):
            item, i = _parse_mapping(lines, i, indent + 2,
                                     first=(rest, lineno))
            result.append(item)
        else:
            result.append(_scalar(rest))
    return result, i


def parse_yaml(text):
    lines = []
    for lineno, raw in enumerate(text.splitlines(), start=1):
        if "\t" in raw[:len(raw) - len(raw.lstrip())]:
            raise ConfigError(f"line {lineno}: tabs not supported")
        stripped = _strip_comment(raw).rstrip()
        if not stripped.strip():
            continue
        indent = len(stripped) - len(stripped.lstrip(" "))
        lines.append((indent, stripped.strip(), lineno))
    if not lines:
        return {}
    value, i = _parse_block(lines, 0, lines[0][0])
    if i != len(lines):
        raise ConfigError(
            f"line {lines[i][2]}: unexpected indentation")
    return value


# --- config ---------------------------------------------------------

def _command_of(section, name):
    if section is None:
        return None
    if isinstance(section, (list, str)):
        command = section
    elif isinstance(section, dict):
        command = section.get("command")
    else:
        raise ConfigError(f"{name}: must be a mapping with command")
    if isinstance(command, str):
        command = shlex.split(command)
    if not isinstance(command, list) or not command \
            or not all(isinstance(c, str) for c in command):
        raise ConfigError(
            f"{name}.command: non-empty argv list or string required")
    return command


def load_config(path):
    path = Path(path)
    if not path.is_file():
        raise ConfigError(f"config not found: {path}")
    config = parse_yaml(path.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise ConfigError("audit.yaml: top level must be a mapping")
    unknown = set(config) - {
        "version", "working_dir", "timeout", "env_allowlist",
        "setup", "test", "list_tests", "coverage", "counts",
        "artifacts", "adapter", "mutations"}
    if unknown:
        raise ConfigError(
            f"audit.yaml: unknown keys {sorted(unknown)}")
    if config.get("version", 1) != 1:
        raise ConfigError("audit.yaml: only version 1 is supported")
    timeout = config.get("timeout", 600)
    if not isinstance(timeout, int) or timeout <= 0:
        raise ConfigError("timeout: positive integer seconds required")
    allowlist = config.get("env_allowlist") or []
    if not isinstance(allowlist, list) \
            or not all(isinstance(n, str) for n in allowlist):
        raise ConfigError("env_allowlist: list of names required")
    counts = config.get("counts") or {}
    if not isinstance(counts, dict):
        raise ConfigError("counts: mapping required")
    fmt = counts.get("format", "none")
    if fmt not in COUNT_FORMATS:
        raise ConfigError(f"counts.format: one of {COUNT_FORMATS}")
    if fmt == "regex" and not counts.get("pattern"):
        raise ConfigError("counts.pattern required for regex format")
    artifacts = config.get("artifacts") or []
    if not isinstance(artifacts, list) \
            or not all(isinstance(a, str) for a in artifacts):
        raise ConfigError("artifacts: list of paths required")
    config["_path"] = str(path)
    config["_dir"] = str(path.resolve().parent)
    config["_timeout"] = timeout
    config["_allowlist"] = allowlist
    config["_counts"] = counts
    config["_artifacts"] = artifacts
    config["_commands"] = {
        name: _command_of(config.get(name), name)
        for name in ("setup", "test", "list_tests")}
    if config["_commands"]["test"] is None:
        raise ConfigError("test.command is required")
    coverage = config.get("coverage")
    if coverage is not None:
        if not isinstance(coverage, dict):
            raise ConfigError("coverage: mapping required")
        config["_coverage_command"] = (_command_of(coverage, "coverage") if coverage.get("command") is not None else None)
    else:
        config["_coverage_command"] = None
    working = config.get("working_dir") or "."
    config["_cwd"] = str((Path(config["_dir"]) / working).resolve())
    return config


# --- counts parsers: return dict or None, never fabricate ----------

def parse_junit(text):
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return None
    suites = [root] if root.tag == "testsuite" \
        else list(root.iter("testsuite"))
    if not suites:
        return None
    totals = {"total": 0, "passed": 0, "failed": 0, "skipped": 0}
    for suite in suites:
        try:
            tests = int(suite.get("tests", 0))
            failures = int(suite.get("failures", 0))
            errors = int(suite.get("errors", 0))
            skipped = int(suite.get("skipped", 0))
        except ValueError:
            return None
        totals["total"] += tests
        totals["failed"] += failures + errors
        totals["skipped"] += skipped
        totals["passed"] += tests - failures - errors - skipped
    return totals


def parse_tap(text):
    total = passed = failed = skipped = 0
    plan = None
    for line in text.splitlines():
        line = line.strip()
        match = re.match(r"^1\.\.(\d+)$", line)
        if match:
            plan = int(match.group(1))
            continue
        match = re.match(r"^(not )?ok\b(.*)$", line)
        if match:
            total += 1
            if "# skip" in line.lower() or "# todo" in line.lower():
                skipped += 1
            elif match.group(1):
                failed += 1
            else:
                passed += 1
    if total == 0 or (plan is not None and plan != total):
        return None
    return {"total": total, "passed": passed,
            "failed": failed, "skipped": skipped}


def parse_jsonlines(text):
    totals = None
    per_test = {"total": 0, "passed": 0, "failed": 0, "skipped": 0}
    seen_test = False
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        if "total" in obj:
            try:
                totals = {
                    "total": int(obj["total"]),
                    "passed": int(obj.get("passed", 0)),
                    "failed": int(obj.get("failed", 0)),
                    "skipped": int(obj.get("skipped", 0)),
                }
            except (TypeError, ValueError):
                return None
        elif obj.get("status") in ("passed", "failed", "skipped"):
            seen_test = True
            per_test["total"] += 1
            per_test[obj["status"]] += 1
    if totals is not None:
        return totals
    return per_test if seen_test else None


def parse_regex(text, pattern):
    match = re.search(pattern, text)
    if not match:
        return None
    groups = match.groupdict()
    if "total" not in groups or groups["total"] is None:
        return None
    try:
        return {
            "total": int(groups["total"]),
            "passed": int(groups.get("passed") or 0),
            "failed": int(groups.get("failed") or 0),
            "skipped": int(groups.get("skipped") or 0),
        }
    except ValueError:
        return None


def parse_counts(fmt, text, pattern=None):
    if fmt == "junit":
        return parse_junit(text)
    if fmt == "tap":
        return parse_tap(text)
    if fmt == "jsonlines":
        return parse_jsonlines(text)
    if fmt == "regex":
        return parse_regex(text, pattern or "")
    return None


# --- adapter ---------------------------------------------------------

def env_fingerprint(environ, allowlist):
    pairs = sorted((name, environ.get(name, ""))
                   for name in allowlist)
    blob = "\n".join(f"{name}={value}" for name, value in pairs)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _hash_artifacts(cwd, artifacts):
    records = []
    for rel in artifacts:
        path = Path(cwd) / rel
        if path.is_file():
            data = path.read_bytes()
            records.append({
                "path": rel, "present": True,
                "sha256": hashlib.sha256(data).hexdigest(),
                "bytes": len(data)})
        else:
            records.append({"path": rel, "present": False,
                            "sha256": None, "bytes": None})
    return records


class GenericAdapter:
    def __init__(self, config, environ=None):
        self.config = config
        self.environ = os.environ if environ is None else environ

    def _env(self):
        allow = self.config["_allowlist"]
        env = {name: self.environ[name] for name in allow
               if name in self.environ}
        env.setdefault("PATH", self.environ.get("PATH", ""))
        return env

    def run_command(self, name, command):
        cwd = self.config["_cwd"]
        started = time.monotonic()
        try:
            proc = subprocess.run(
                command, cwd=cwd, env=self._env(),
                capture_output=True, text=True,
                timeout=self.config["_timeout"])
            exit_code, stdout, stderr = (proc.returncode,
                                         proc.stdout, proc.stderr)
            timed_out = False
        except subprocess.TimeoutExpired as exc:
            exit_code, timed_out = None, True
            stdout = exc.stdout.decode() if isinstance(
                exc.stdout, bytes) else (exc.stdout or "")
            stderr = exc.stderr.decode() if isinstance(
                exc.stderr, bytes) else (exc.stderr or "")
        duration = round(time.monotonic() - started, 3)
        counts, confidence = None, "low"
        if name == "test":
            counts, confidence = self._counts(stdout, stderr)
        return {
            "name": name,
            "command": command,
            "cwd": cwd,
            "env_allowlist": sorted(self.config["_allowlist"]),
            "env_fingerprint": env_fingerprint(
                self.environ, self.config["_allowlist"]),
            "exit_code": exit_code,
            "timed_out": timed_out,
            "passed": exit_code == 0,
            "duration_s": duration,
            "counts": counts,
            "confidence": confidence,
            "stdout_tail": stdout[-2000:],
            "stderr_tail": stderr[-2000:],
            "_stdout": stdout,
        }

    def _counts(self, stdout, stderr):
        spec = self.config["_counts"]
        fmt = spec.get("format", "none")
        if fmt == "none":
            return None, "low"
        source = spec.get("source", "stdout")
        if source == "stdout":
            text = stdout
        elif source == "stderr":
            text = stderr
        else:
            path = Path(self.config["_cwd"]) / source
            text = path.read_text(encoding="utf-8",
                                  errors="replace") \
                if path.is_file() else ""
        counts = parse_counts(fmt, text, spec.get("pattern"))
        if counts is None:
            return None, "low"
        return counts, "high"

    def inventory(self):
        command = self.config["_commands"]["list_tests"]
        if command is None:
            return {"status": "not_checked",
                    "reason": "no list_tests command declared",
                    "tests": None, "confidence": "low"}
        record = self.run_command("list_tests", command)
        tests = [ln.strip() for ln in
                 record.pop("_stdout").splitlines() if ln.strip()]
        return {"status": "ok" if record["passed"] else "failed",
                "tests": tests, "count": len(tests),
                "confidence": "high" if record["passed"] else "low",
                "record": record}

    def baseline(self):
        records = []
        setup = self.config["_commands"]["setup"]
        if setup is not None:
            record = self.run_command("setup", setup)
            record.pop("_stdout")
            records.append(record)
            if not record["passed"]:
                return {"status": "failed", "stage": "setup",
                        "records": records}
        record = self.run_command(
            "test", self.config["_commands"]["test"])
        record.pop("_stdout")
        records.append(record)
        return {"status": "ok" if record["passed"] else "failed",
                "stage": "test", "records": records,
                "counts": record["counts"],
                "confidence": record["confidence"],
                "artifacts": _hash_artifacts(
                    self.config["_cwd"],
                    self.config["_artifacts"])}

    def pack(self, out_dir):
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        evidence = {
            "schema": SCHEMA,
            "adapter": "generic",
            "config": self.config["_path"],
            "created_at": datetime.now(timezone.utc).isoformat(),
            "inventory": self.inventory(),
            "baseline": self.baseline(),
        }
        (out / "evidence.json").write_text(
            json.dumps(evidence, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")
        manifest = {"schema": "audit-pack-manifest/1", "files": {}}
        for path in sorted(out.iterdir()):
            if path.is_file() and path.name != "manifest.json":
                manifest["files"][path.name] = hashlib.sha256(
                    path.read_bytes()).hexdigest()
        (out / "manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")
        return evidence


def validate_pack(pack_dir):
    pack = Path(pack_dir)
    manifest_path = pack / "manifest.json"
    if not manifest_path.is_file():
        return False, ["manifest.json missing"]
    try:
        manifest = json.loads(
            manifest_path.read_text(encoding="utf-8"))
        evidence = json.loads(
            (pack / "evidence.json").read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        return False, [f"unreadable pack: {exc}"]
    problems = []
    if evidence.get("schema") != SCHEMA:
        problems.append("evidence schema mismatch")
    for name, digest in manifest.get("files", {}).items():
        path = pack / name
        if not path.is_file():
            problems.append(f"{name} missing")
        elif hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            problems.append(f"{name} hash mismatch")
    return not problems, problems


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(
        description="generic audit adapter (A5a)")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("inventory", "baseline", "pack"):
        p = sub.add_parser(name)
        p.add_argument("--config", default="audit.yaml")
        if name == "pack":
            p.add_argument("--out", required=True)
    p = sub.add_parser("validate")
    p.add_argument("pack_dir")
    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            ok, problems = validate_pack(args.pack_dir)
            print(json.dumps({"valid": ok, "problems": problems},
                             indent=2))
            return 0 if ok else 1
        adapter = GenericAdapter(load_config(args.config))
        if args.command == "inventory":
            result = adapter.inventory()
            print(json.dumps(result, indent=2, sort_keys=True))
            return 0 if result["status"] == "ok" else 1
        if args.command == "baseline":
            result = adapter.baseline()
            print(json.dumps(result, indent=2, sort_keys=True))
            return 0 if result["status"] == "ok" else 1
        evidence = adapter.pack(args.out)
        ok, problems = validate_pack(args.out)
        print(json.dumps(
            {"pack": args.out, "valid": ok, "problems": problems,
             "baseline_status": evidence["baseline"]["status"],
             "counts": evidence["baseline"].get("counts"),
             "confidence": evidence["baseline"].get("confidence")},
            indent=2, sort_keys=True))
        return 0 if ok and evidence["baseline"]["status"] == "ok" \
            else 1
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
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

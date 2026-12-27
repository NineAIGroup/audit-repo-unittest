#!/usr/bin/env python3
"""auditctl discover: declare supported scope + not_checked (A10).

Discover inspects a repo's marker files (never executes repo
code) and reports, per audit dimension, whether this toolkit
can measure it, with which adapter, and at what confidence.
Unsupported dimensions are ``not_checked`` with a reason.
Discover never estimates a number and never upgrades a guess
into a confident audit: an unsupported repo gets an explicit
scope report saying so.

Dimensions: inventory, baseline, coverage, mutation.

Adapter selection, in order:
1. ``audit.yaml`` present -> generic adapter (A5a contract);
   a Python repo with ``adapter:`` in the config also gets the
   pytest/unittest adapter (A5b) for coverage/mutation.
2. Python markers (pyproject.toml / setup.py / requirements.txt
   / test_*.py) -> pytest/unittest adapter.
3. Anything else -> no stack adapter; generic fallback is
   available only once an audit.yaml declares the commands,
   so every dimension is not_checked until then.

Confidence: high = dedicated adapter + markers agree;
medium = generic contract declared but counts depend on the
declared parser; low = fallback only.  not_checked always
carries confidence ``none`` -- there is no measurement.
"""
import argparse
import json
import sys
from pathlib import Path

SCHEMA = "audit-discover/1"
DIMENSIONS = ("inventory", "baseline", "coverage", "mutation")

STACK_MARKERS = {
    "python": ("pyproject.toml", "setup.py", "setup.cfg",
               "requirements.txt", "Pipfile"),
    "node": ("package.json",),
    "go": ("go.mod",),
    "rust": ("Cargo.toml",),
    "java": ("pom.xml", "build.gradle", "build.gradle.kts"),
    "ruby": ("Gemfile",),
    "php": ("composer.json",),
    "dotnet": ("*.csproj", "*.sln"),
}


def _has(root, names):
    found = []
    for name in names:
        if "*" in name:
            found.extend(str(p.relative_to(root))
                         for p in sorted(root.glob(name)))
        elif (root / name).is_file():
            found.append(name)
    return found


def _python_test_style(root):
    styles = []
    if _has(root, ("pytest.ini", "tox.ini")):
        styles.append("pytest")
    pyproject = root / "pyproject.toml"
    if pyproject.is_file() and "pytest" in pyproject.read_text(
            encoding="utf-8", errors="replace"):
        if "pytest" not in styles:
            styles.append("pytest")
    test_files = [p for p in root.rglob("test_*.py")
                  if ".git" not in p.parts
                  and "__pycache__" not in p.parts]
    if any(p.name == "conftest.py" for p in root.rglob("conftest.py")):
        if "pytest" not in styles:
            styles.append("pytest")
    if test_files and "pytest" not in styles:
        styles.append("unittest-or-pytest-style")
    return styles, len(test_files)


def _dimension(status, adapter, confidence, reason):
    return {"status": status, "adapter": adapter,
            "confidence": confidence, "reason": reason}


def _not_checked(reason):
    return _dimension("not_checked", None, "none", reason)


def discover(repo):
    root = Path(repo)
    if not root.is_dir():
        return {"schema": SCHEMA, "repo": str(repo),
                "supported": False,
                "error": "repo path is not a directory",
                "stacks": [], "adapters": [],
                "dimensions": {d: _not_checked(
                    "repo path is not a directory")
                    for d in DIMENSIONS}}
    stacks = []
    markers = {}
    for stack, names in STACK_MARKERS.items():
        found = _has(root, names)
        if found:
            stacks.append(stack)
            markers[stack] = found
    has_config = (root / "audit.yaml").is_file()
    config_text = (root / "audit.yaml").read_text(
        encoding="utf-8", errors="replace") if has_config else ""
    python_styles, test_file_count = ([], 0)
    if "python" in stacks or list(root.rglob("test_*.py")):
        python_styles, test_file_count = _python_test_style(root)
        if test_file_count and "python" not in stacks:
            stacks.append("python")
            markers["python"] = ["test_*.py present"]

    adapters = []
    dimensions = {}
    if "python" in stacks:
        adapters.append("pytest/unittest")
        style = ", ".join(python_styles) or "no test files found"
        if test_file_count:
            dimensions["inventory"] = _dimension(
                "supported", "pytest/unittest", "high",
                f"{test_file_count} test file(s), style: {style}")
            dimensions["baseline"] = _dimension(
                "supported", "pytest/unittest", "high",
                "builtin runner or pytest when installed; "
                "fixture-heavy tests lower confidence at run time")
            dimensions["coverage"] = _dimension(
                "supported", "coverage.py", "high",
                "coverage.py JSON totals when coverage.py is "
                "installed, else not_checked at run time")
            dimensions["mutation"] = _dimension(
                "supported", "pytest/unittest", "medium",
                "config-declared patch entries, exactly-once "
                "verified, hash-proven restore")
        else:
            for dim in DIMENSIONS:
                dimensions[dim] = _not_checked(
                    "python markers present but no test_*.py "
                    "files found; nothing to measure")
    if has_config:
        if "generic" not in adapters:
            adapters.append("generic")
        generic_dims = {
            "inventory": _dimension(
                "supported", "generic", "medium",
                "audit.yaml list_tests if declared, else "
                "not_checked at run time"),
            "baseline": _dimension(
                "supported", "generic", "medium",
                "exit code always; counts only via declared "
                "parser, else confidence low"),
            "coverage": _dimension(
                "supported", "generic", "medium",
                "declared coverage command/artifact hashed; "
                "parsing is stack-specific"),
            "mutation": _not_checked(
                "generic adapter does not mutate; needs a stack "
                "adapter or declared patch entries"),
        }
        for dim, info in generic_dims.items():
            current = dimensions.get(dim)
            if current is None or current["status"] == "not_checked":
                dimensions[dim] = info
    for dim in DIMENSIONS:
        dimensions.setdefault(dim, _not_checked(
            "no supported stack adapter for "
            f"{', '.join(stacks) if stacks else 'unknown stack'}; "
            "add an audit.yaml to use the generic adapter"))
    supported = any(d["status"] == "supported"
                    for d in dimensions.values())
    return {
        "schema": SCHEMA,
        "repo": str(root),
        "supported": supported,
        "stacks": stacks,
        "markers": markers,
        "audit_yaml": has_config,
        "python_test_styles": python_styles,
        "adapters": adapters,
        "dimensions": {d: dimensions[d] for d in DIMENSIONS},
        "note": ("scope declaration only; no repo code was "
                 "executed and no numbers were estimated"),
    }


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(
        description="declare supported audit scope (A10)")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    report = discover(args.repo)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(f"repo: {report['repo']}")
        print(f"stacks: {', '.join(report['stacks']) or 'unknown'}")
        print(f"adapters: {', '.join(report['adapters']) or 'none'}")
        print(f"supported: {report['supported']}")
        for dim in DIMENSIONS:
            info = report["dimensions"][dim]
            print(f"{dim}: {info['status']} "
                  f"(adapter={info['adapter']}, "
                  f"confidence={info['confidence']}) "
                  f"-- {info['reason']}")
        print(report["note"])
    # Discover succeeds as a scope report even when the answer
    # is "not supported"; that honesty is the deliverable.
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

#!/usr/bin/env python3
"""Build a deterministic self-audit manifest of this toolkit.

The manifest lists every shipped file (relative path, size, sha256)
in sorted order, excluding VCS/cache/generated artefacts. Release
packaging: run this at release time, ship the manifest beside the
tarball, and record its sha256 in the release notes / an external
anchor; a consumer recomputes the manifest and compares hashes to
prove the toolkit they ran is the toolkit that was released.
CI runs it on every push and uploads the manifest as an artefact.

Usage: python3 scripts/auditctl.py self-audit --root . \
           --out self-audit-manifest.json
       python3 scripts/auditctl.py self-audit --root . \
           --verify self-audit-manifest.json
Stdlib only. No timestamps: same tree -> identical manifest bytes.
--verify recomputes the manifest and exits 1 on any difference
(missing/extra/changed file), so a release tag workflow can fail
closed when the shipped tree is not the manifest tree (NIN-904).
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

EXCLUDE_DIRS = {".git", "__pycache__", ".coverage"}
EXCLUDE_NAMES = {"self-audit-manifest.json", "coverage.json",
                 ".coverage"}
EXCLUDE_SUFFIXES = {".pyc"}


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_manifest(root, out=None):
    root = Path(root).resolve()
    out_resolved = Path(out).resolve() if out else None
    files = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        rel = path.relative_to(root)
        if any(part in EXCLUDE_DIRS for part in rel.parts):
            continue
        if rel.name in EXCLUDE_NAMES:
            continue
        if rel.suffix in EXCLUDE_SUFFIXES:
            continue
        if out_resolved is not None and path.resolve() == out_resolved:
            continue
        files.append({"path": rel.as_posix(),
                      "size": path.stat().st_size,
                      "sha256": _sha256(path)})
    return {"tool": "audit-repo-unittest self-audit manifest",
            "file_count": len(files), "files": files}


def write_manifest(root, out):
    manifest = build_manifest(root, out=out)
    text = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    Path(out).write_text(text)
    return manifest, hashlib.sha256(text.encode()).hexdigest()


def verify_manifest(root, manifest_path):
    """Return (ok, problems): recompute and compare to a manifest."""
    try:
        recorded = json.loads(Path(manifest_path).read_text())
    except (OSError, ValueError) as exc:
        return False, [f"cannot read manifest: {exc}"]
    current = build_manifest(root, out=manifest_path)
    rec = {f["path"]: f for f in recorded.get("files", [])
           if isinstance(f, dict) and "path" in f}
    cur = {f["path"]: f for f in current["files"]}
    problems = []
    for path in sorted(set(rec) | set(cur)):
        if path not in cur:
            problems.append(f"{path}: in manifest, missing on disk")
        elif path not in rec:
            problems.append(f"{path}: on disk, not in manifest")
        elif rec[path].get("sha256") != cur[path]["sha256"] \
                or rec[path].get("size") != cur[path]["size"]:
            problems.append(f"{path}: sha256/size differs")
    return not problems, problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".")
    parser.add_argument("--out", default="self-audit-manifest.json")
    parser.add_argument("--verify", default=None, metavar="MANIFEST",
                        help="recompute and compare; exit 1 on "
                             "any difference, write nothing")
    args = parser.parse_args(argv)
    if args.verify:
        ok, problems = verify_manifest(args.root, args.verify)
        for problem in problems:
            print(f"FAIL {problem}")
        print("self-audit verify:", "PASS" if ok else "FAIL")
        return 0 if ok else 1
    manifest, digest = write_manifest(args.root, args.out)
    print(f"self-audit manifest: {manifest['file_count']} files")
    print(f"manifest sha256: {digest}")
    print(f"written: {args.out}")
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

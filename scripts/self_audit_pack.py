#!/usr/bin/env python3
"""Build a deterministic self-audit manifest of this toolkit.

The manifest lists every shipped file (relative path, size, sha256)
in sorted order, excluding VCS/cache/generated artefacts. Release
packaging: run this at release time, ship the manifest beside the
tarball, and record its sha256 in the release notes / an external
anchor; a consumer recomputes the manifest and compares hashes to
prove the toolkit they ran is the toolkit that was released.
CI runs it on every push and uploads the manifest as an artefact.

Usage: python3 scripts/self_audit_pack.py --root . \
           --out self-audit-manifest.json
Stdlib only. No timestamps: same tree -> identical manifest bytes.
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".")
    parser.add_argument("--out", default="self-audit-manifest.json")
    args = parser.parse_args(argv)
    manifest, digest = write_manifest(args.root, args.out)
    print(f"self-audit manifest: {manifest['file_count']} files")
    print(f"manifest sha256: {digest}")
    print(f"written: {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Default temp sandbox folder per audited project (NIN-922).

Several projects audited at the same time must not share one fixed
temp sandbox path. The default sandbox root for a project is

    <temp>/<project-path-key>/...

where the key is ``v1-`` plus the first 16 hex chars of
SHA-256 over a domain-separated, canonicalised project path:
the path is made absolute against the caller's cwd, symlinks are
resolved, trailing slashes and ``..`` segments disappear, and the
result is Unicode-NFC normalised before hashing. The same project
therefore always maps to the same folder, different projects map
to different folders (16 hex chars = 64 bits; a collision needs
~2^32 distinct project paths by birthday bound, far beyond audit
use, and the ``v1-`` prefix leaves room to lengthen later), and
concurrent audits of different projects do not collide. Case is
not folded: whether ``Foo`` and ``foo`` are the same folder is the
filesystem's semantics, not this helper's guess. Bind mounts that
expose one directory at two unrelated paths are a known limit:
they hash as two projects.

Only *default* paths use the key. A sandbox/log/output path the
user explicitly configured is used exactly as given, and
``tempfile.TemporaryDirectory()`` random names already do not
collide, so they are left alone.

Usage:
  python3 scripts/temp_sandbox.py <project-folder> [--base DIR]
                                  [--mkdir]
Prints the default temp sandbox root for the project. ``--mkdir``
creates it (mode 0700) after verifying it is a real directory
owned by the current user; a pre-placed symlink, file, or
other-owned directory at that path fails closed instead of being
followed. Exit 2 on a missing/non-directory project path or an
unsafe pre-existing folder. Stdlib only.
"""
import argparse
import hashlib
import os
import stat
import sys
import tempfile
import unicodedata
from pathlib import Path

_DOMAIN = b"audit-temp-sandbox-v1\x00"
DEFAULT_KEY_HEX_LENGTH = 16


def canonical_project_path(project_path):
    """Absolute, symlink-resolved Path for an existing directory.

    Relative paths are taken against the caller's cwd. A missing
    path or a non-directory raises instead of hashing a guess:
    ``resolve(strict=False)`` on a path that does not exist yet is
    not stable (a symlink created later would change the key).
    """
    path = Path(project_path).expanduser()
    if not path.exists():
        raise FileNotFoundError(
            f"project path does not exist: {project_path}")
    if not path.is_dir():
        raise NotADirectoryError(
            f"project path is not a directory: {project_path}")
    return path.resolve(strict=True)


def project_path_key(project_path, length=DEFAULT_KEY_HEX_LENGTH):
    """Stable ``v1-<hex>`` key for a project folder path."""
    if not 8 <= length <= 64:
        raise ValueError("key hex length must be between 8 and 64")
    canonical = unicodedata.normalize(
        "NFC", str(canonical_project_path(project_path)))
    digest = hashlib.sha256(
        _DOMAIN + canonical.encode("utf-8")).hexdigest()
    return f"v1-{digest[:length]}"


def default_temp_sandbox_dir(project_path, base=None):
    """``<base or system temp>/<project-path-key>`` (pure: no mkdir)."""
    root = (Path(base).expanduser() if base is not None
            else Path(tempfile.gettempdir()))
    return root / project_path_key(project_path)


def ensure_temp_sandbox_dir(project_path, base=None):
    """Create the default sandbox root safely and return it.

    The temp folder is shared, so a pre-placed symlink or another
    user's directory at the hashed path must not be followed or
    reused: verify a real directory owned by the current user,
    fail closed otherwise, and tighten permissions to 0700.
    Idempotent for the same project; never deletes anything.
    """
    target = default_temp_sandbox_dir(project_path, base=base)
    try:
        target.mkdir(mode=0o700, parents=True, exist_ok=False)
    except FileExistsError:
        pass
    info = target.lstat()
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        raise RuntimeError(
            f"refusing unsafe sandbox path (not a real directory): "
            f"{target}")
    if hasattr(os, "getuid") and info.st_uid != os.getuid():
        raise RuntimeError(
            f"refusing sandbox path owned by another user: {target}")
    os.chmod(target, 0o700)
    return target


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", help="audited project folder")
    parser.add_argument("--base", default=None,
                        help="temp root (default: system temp dir)")
    parser.add_argument("--mkdir", action="store_true",
                        help="create the folder (0700, verified)")
    args = parser.parse_args(argv)
    try:
        if args.mkdir:
            target = ensure_temp_sandbox_dir(args.project,
                                             base=args.base)
        else:
            target = default_temp_sandbox_dir(args.project,
                                              base=args.base)
    except (FileNotFoundError, NotADirectoryError, RuntimeError,
            ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(target)
    return 0


if __name__ == "__main__":
    sys.exit(main())

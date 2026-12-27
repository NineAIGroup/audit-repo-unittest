#!/usr/bin/env python3
"""A8-L1 external anchor for audit packs (NIN-878).

Proof levels:
  L0  no external anchor: the pack only proves internal
      consistency; the author could rewrite every file and every
      hash in it and nothing outside the pack would disagree.
  L1  the pack bundle hash was posted to an append-only place the
      author cannot quietly rewrite (a Linear issue comment, an
      annotated git tag pushed to a remote, ...). Any later
      tampering with a packed file changes the recomputed bundle
      hash, so a third party holding only the pack plus the anchor
      receipt detects it.
  L2  trusted timestamp + author/reviewer signatures. Design only
      (NIN-894); this module never claims L2.

The bundle hash is sha256 over the canonical manifest lines
"<file sha256>  <relative path>\n" for every regular file in the
pack, sorted by path, excluding the receipt itself
(json/anchor-receipt.json). Symlinks are refused: a pack must be
self-contained bytes, not pointers.

Anchoring never fails silently. Every attempt is recorded in the
receipt; if no attempt succeeds the receipt still lands in the
pack with proof_level L0 and a deviation entry, and the command
exits nonzero. A pack must never look anchored when it is not.

Backends:
  --git-repo DIR [--git-remote NAME] [--no-push]
      Create an annotated tag anchor/<bundle-hash-12> in DIR whose
      message carries the full bundle hash, and push it. The tag
      object sha is the receipt reference. Re-anchoring the same
      bundle is idempotent when the existing tag message carries
      the same hash; a same-named tag with a different message is
      a deviation, never overwritten.
  --command CMD
      Run CMD via the shell with the anchor payload on stdin
      (e.g. a Linear CLI comment add). Stdout is captured as the
      receipt reference (URL / id, first non-empty line, truncated);
      a nonzero exit is a recorded deviation.

Usage:
  anchor.py hash   --pack DIR
  anchor.py anchor --pack DIR [--label TEXT]
                   [--git-repo DIR [--git-remote origin] [--no-push]]
                   [--command CMD ...]
  anchor.py verify --pack DIR [--receipt FILE]

Stdlib only. The git backend shells out to git; the command
backend shells out to whatever the operator declared.
"""
import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

RECEIPT_REL = "json/anchor-receipt.json"
SCHEMA = "anchor-receipt/1.0"
LEVELS = {
    "L0": "L0 (no external anchor; internal consistency only)",
    "L1": "L1 (bundle hash anchored outside the pack)",
    "L2": "L2 (trusted timestamp + signatures; design only, "
          "NIN-894)",
}


def _now():
    return datetime.now(timezone.utc).isoformat()


def pack_manifest(pack_dir):
    """[(relpath, sha256, bytes)] for every pack file except the
    receipt, sorted by relpath. Raises ValueError on symlinks or
    a missing/empty pack."""
    root = Path(pack_dir)
    if not root.is_dir():
        raise ValueError(f"pack dir not found: {root}")
    entries = []
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if path.is_symlink():
            raise ValueError(
                f"pack contains a symlink, refusing: {rel}")
        if not path.is_file() or rel == RECEIPT_REL:
            continue
        data = path.read_bytes()
        entries.append((rel, hashlib.sha256(data).hexdigest(),
                        len(data)))
    if not entries:
        raise ValueError(f"pack {root} has no files to anchor")
    return entries


def bundle_hash(entries):
    canonical = "".join(f"{sha}  {rel}\n"
                        for rel, sha, _ in entries)
    return hashlib.sha256(canonical.encode()).hexdigest()


def anchor_payload(label, digest, entries):
    lines = [
        "audit-pack anchor (A8-L1, NIN-878)",
        f"label: {label}",
        f"bundle_sha256: {digest}",
        f"files: {len(entries)}",
        f"anchored_at: {_now()}",
        "Verify: recompute the pack manifest (sha256 per file, "
        "canonical lines '<sha256>  <relpath>', receipt "
        "json/anchor-receipt.json excluded); the bundle hash must "
        "equal bundle_sha256 above.",
    ]
    return "\n".join(lines) + "\n"


def _run(argv, **kwargs):
    return subprocess.run(argv, capture_output=True, text=True,
                          timeout=120, **kwargs)


def anchor_git(repo, remote, push, label, digest, entries):
    """Return (record, deviation). Exactly one is not None."""
    repo = Path(repo)
    tag = f"anchor/{digest[:12]}"
    payload = anchor_payload(label, digest, entries)
    existing = _run(["git", "-C", str(repo), "tag", "-l", tag])
    if existing.returncode != 0:
        return None, (f"git anchor: {repo} is not a usable git "
                      f"repo: {existing.stderr.strip()[:200]}")
    if existing.stdout.strip() == tag:
        msg = _run(["git", "-C", str(repo), "tag", "-l", tag,
                    "--format=%(contents)"])
        if digest not in msg.stdout:
            return None, (f"git anchor: tag {tag} already exists "
                          "with a different bundle hash; refusing "
                          "to overwrite")
        record_note = "tag already existed with same hash"
    else:
        made = _run(["git", "-C", str(repo), "tag", "-a", tag,
                     "-m", payload])
        if made.returncode != 0:
            return None, ("git anchor: tag creation failed: "
                          + made.stderr.strip()[:200])
        record_note = "annotated tag created"
    tag_sha = _run(["git", "-C", str(repo), "rev-parse",
                    f"{tag}^{{tag}}"]).stdout.strip()
    commit = _run(["git", "-C", str(repo), "rev-parse",
                   f"{tag}^{{commit}}"]).stdout.strip()
    record = {"backend": "git-tag", "tag": tag,
              "tag_object": tag_sha, "tagged_commit": commit,
              "repo": str(repo), "remote": remote if push else None,
              "pushed": False, "external": False,
              "note": record_note, "at": _now()}
    if push:
        pushed = _run(["git", "-C", str(repo), "push", remote,
                       f"refs/tags/{tag}"])
        if pushed.returncode != 0:
            return None, ("git anchor: push of tag "
                          f"{tag} to {remote} failed: "
                          + (pushed.stderr or pushed.stdout)
                          .strip()[:300])
        record["pushed"] = True
        record["external"] = True
    return record, None


def anchor_command(command, label, digest, entries):
    """Return (record, deviation). Exactly one is not None."""
    payload = anchor_payload(label, digest, entries)
    try:
        done = subprocess.run(command, shell=True, input=payload,
                              capture_output=True, text=True,
                              timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, f"command anchor: could not run: {exc}"
    if done.returncode != 0:
        tail = (done.stderr or done.stdout).strip()[:300]
        return None, (f"command anchor: exit {done.returncode}: "
                      f"{tail}")
    ref_lines = [ln.strip() for ln in done.stdout.splitlines()
                 if ln.strip()]
    reference = ref_lines[0][:500] if ref_lines else ""
    try:
        parsed = json.loads(done.stdout)
    except ValueError:
        parsed = None
    if isinstance(parsed, dict):
        # e.g. a Linear CLI JSON reply: prefer a stable URL/id
        # over the raw first line "{" as the receipt reference.
        stack = [parsed]
        found = {}
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                for key in ("url", "id"):
                    if key not in found and isinstance(
                            node.get(key), str):
                        found[key] = node[key]
                stack.extend(node.values())
            elif isinstance(node, list):
                stack.extend(node)
        if found:
            reference = " ".join(
                f"{k}={found[k]}" for k in ("url", "id")
                if k in found)[:500]
    return {"backend": "command", "external": True,
            "command": command,
            "reference": reference,
            "stdout_tail": done.stdout.strip()[-500:],
            "at": _now()}, None


def run_anchor(pack_dir, label, git_repo=None, git_remote="origin",
               git_push=True, commands=()):
    """Anchor a pack; always write the receipt into the pack.
    Returns (ok, receipt). ok only when >=1 anchor succeeded."""
    entries = pack_manifest(pack_dir)
    digest = bundle_hash(entries)
    anchors, deviations = [], []
    if git_repo:
        record, deviation = anchor_git(
            git_repo, git_remote, git_push, label, digest, entries)
        (anchors if record else deviations).append(
            record or deviation)
    for command in commands or ():
        record, deviation = anchor_command(
            command, label, digest, entries)
        (anchors if record else deviations).append(
            record or deviation)
    if not anchors and not deviations:
        deviations.append("no anchor backend was requested; "
                          "pack is unanchored")
    external = [a for a in anchors if a.get("external")]
    if anchors and not external:
        deviations.append(
            "anchor exists only locally (unpushed git tag); "
            "not an external anchor, proof level stays L0")
    receipt = {
        "schema": SCHEMA,
        "label": label,
        "bundle_sha256": digest,
        "files": [{"path": rel, "sha256": sha, "bytes": size}
                  for rel, sha, size in entries],
        "anchors": anchors,
        "deviations": deviations,
        "proof_level": "L1" if external else "L0",
        "created_at": _now(),
    }
    receipt_path = Path(pack_dir) / RECEIPT_REL
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_text(
        json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    return bool(external), receipt


def verify_pack(pack_dir, receipt=None):
    """Recompute from pack + receipt only. Returns (ok, level,
    errors). Tampered, missing, or extra files all fail."""
    root = Path(pack_dir)
    if receipt is None:
        receipt_path = root / RECEIPT_REL
        if not receipt_path.is_file():
            return False, "L0", [
                f"no anchor receipt at {RECEIPT_REL}; pack is "
                "L0 (internal consistency only), nothing external "
                "to verify against"]
        try:
            receipt = json.loads(receipt_path.read_text())
        except (OSError, ValueError) as exc:
            return False, "L0", [f"receipt unreadable: {exc}"]
    errors = []
    if not isinstance(receipt, dict) \
            or receipt.get("schema") != SCHEMA:
        return False, "L0", ["receipt schema is not "
                             f"{SCHEMA}"]
    try:
        entries = pack_manifest(root)
    except ValueError as exc:
        return False, receipt.get("proof_level", "L0"), [str(exc)]
    want = {f.get("path"): f.get("sha256")
            for f in receipt.get("files") or []
            if isinstance(f, dict)}
    got = {rel: sha for rel, sha, _ in entries}
    for rel in sorted(set(want) - set(got)):
        errors.append(f"packed file missing: {rel}")
    for rel in sorted(set(got) - set(want)):
        errors.append(f"unanchored extra file in pack: {rel}")
    for rel in sorted(set(want) & set(got)):
        if want[rel] != got[rel]:
            errors.append(f"packed file tampered (sha256 "
                          f"mismatch): {rel}")
    digest = bundle_hash(entries)
    if digest != receipt.get("bundle_sha256"):
        errors.append(
            f"bundle hash mismatch: recomputed {digest} != "
            f"anchored {receipt.get('bundle_sha256')}")
    level = receipt.get("proof_level")
    if level not in ("L0", "L1"):
        errors.append(f"receipt proof_level {level!r} is not "
                      "L0/L1 (L2 is design-only, NIN-894)")
        level = "L0"
    if level == "L1" and not any(
            a.get("external") for a in receipt.get("anchors") or []
            if isinstance(a, dict)):
        errors.append("receipt claims L1 but lists no external "
                      "anchor")
    if level == "L0" and any(
            a.get("external") for a in receipt.get("anchors") or []
            if isinstance(a, dict)):
        errors.append("receipt lists external anchors but claims "
                      "L0; inconsistent receipt")
    return not errors, level, errors


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="subcommand", required=True)
    p_hash = sub.add_parser("hash", help="print bundle hash + "
                                         "manifest")
    p_hash.add_argument("--pack", required=True)
    p_anchor = sub.add_parser("anchor", help="anchor + write "
                                             "receipt into pack")
    p_anchor.add_argument("--pack", required=True)
    p_anchor.add_argument("--label", default="audit pack")
    p_anchor.add_argument("--git-repo", default=None,
                          help="git repo to hold the anchor tag")
    p_anchor.add_argument("--git-remote", default="origin")
    p_anchor.add_argument("--no-push", action="store_true",
                          help="create the tag locally only "
                               "(not an external anchor yet)")
    p_anchor.add_argument("--command", action="append", default=[],
                          help="shell command receiving the anchor "
                               "payload on stdin (repeatable)")
    p_verify = sub.add_parser("verify", help="verify pack against "
                                             "its receipt")
    p_verify.add_argument("--pack", required=True)
    p_verify.add_argument("--receipt", default=None,
                          help="receipt file (default: "
                               "pack/json/anchor-receipt.json)")
    args = parser.parse_args(argv)
    try:
        if args.subcommand == "hash":
            entries = pack_manifest(args.pack)
            for rel, sha, size in entries:
                print(f"{sha}  {rel}  ({size} bytes)")
            print(f"bundle_sha256: {bundle_hash(entries)}")
            return 0
        if args.subcommand == "anchor":
            ok, receipt = run_anchor(
                args.pack, args.label, git_repo=args.git_repo,
                git_remote=args.git_remote,
                git_push=not args.no_push, commands=args.command)
            print(f"bundle_sha256: {receipt['bundle_sha256']}")
            for record in receipt["anchors"]:
                print(f"anchored via {record['backend']}: "
                      f"{record.get('tag') or record.get('reference')}")
            for deviation in receipt["deviations"]:
                print(f"DEVIATION: {deviation}")
            print(f"proof level: {LEVELS[receipt['proof_level']]}")
            print(f"receipt: {Path(args.pack) / RECEIPT_REL}")
            return 0 if ok else 1
        receipt = None
        if args.receipt:
            receipt = json.loads(Path(args.receipt).read_text())
        ok, level, errors = verify_pack(args.pack, receipt)
        for error in errors:
            print(f"ERROR: {error}")
        print(f"proof level: {LEVELS[level]}")
        print("verify:", "PASS" if ok else "FAIL")
        return 0 if ok else 1
    except (ValueError, OSError) as exc:
        print(f"ERROR: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())

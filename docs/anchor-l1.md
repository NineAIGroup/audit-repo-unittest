# A8-L1 external anchor (NIN-878)

## Why

Hashes inside a pack only prove the pack is internally
consistent: whoever wrote the pack can rewrite a file and its
hash together. L1 breaks that symmetry by posting the pack's
bundle hash somewhere append-only that the author cannot quietly
rewrite — a Linear issue comment, or an annotated git tag pushed
to a remote. After that, tampering with any packed file changes
the recomputed bundle hash, and a third party holding only the
pack plus the anchor receipt detects it.

## Proof levels (first page of every report)

| Level | Meaning |
|---|---|
| L0 | No external anchor. Internal consistency only. |
| L1 | Bundle hash anchored outside the pack; receipt in `json/anchor-receipt.json`. |
| L2 | Trusted timestamp + author/reviewer signatures. Design only (NIN-894), never claimed by this tooling. |

The report templates carry a proof-level line on the first page;
fill it from the receipt, never from intention.

## How

```sh
# inspect what would be anchored
python3 scripts/auditctl.py anchor hash --pack PACK_DIR

# anchor via a pushed annotated git tag
python3 scripts/auditctl.py anchor anchor --pack PACK_DIR \
    --label "audit <id>" --git-repo ANCHOR_REPO

# anchor via an external command (payload on stdin); e.g. a
# Linear comment through whatever CLI the operator uses
python3 scripts/auditctl.py anchor anchor --pack PACK_DIR \
    --label "audit <id>" \
    --command 'linear comment add --issue NIN-XXX --body-file -'

# third-party check, pack + receipt only
python3 scripts/auditctl.py anchor verify --pack PACK_DIR
```

Bundle hash: sha256 over canonical manifest lines
`<file sha256>  <relative path>\n`, sorted by path, covering
every regular file in the pack except the receipt itself
(`json/anchor-receipt.json`). Symlinks are refused.

## Failure is a deviation, never a silent success

Every anchor attempt is recorded in the receipt. If no attempt
succeeds (command exits nonzero, tag push fails, no backend
requested, tag created but not pushed), the receipt still lands
in the pack with `proof_level: L0` and a `deviations` entry, and
the command exits nonzero. A same-named tag carrying a different
bundle hash is refused, never overwritten; re-anchoring the same
bundle is idempotent.

## Limits

- L1 proves the pack has not changed since anchoring. It does
  not prove the contents were true, complete, or produced when
  claimed (that is what L2 timestamps/signatures are for).
- The anchor is only as append-only as its host: a Linear
  comment can be edited by its author (the edit is visible in
  history, but a verifier must actually look), and a git tag can
  be force-moved by anyone with write access to that remote.
  Prefer a host where the author has comment/tag rights but not
  silent-rewrite rights, and record the reference (comment
  URL/id, tag object sha) in the receipt.
- `verify` checks pack against receipt; comparing the receipt's
  bundle hash against the external anchor itself is a human (or
  future L2 validator) step — the receipt names where to look.

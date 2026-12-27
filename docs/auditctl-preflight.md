# auditctl + preflight (NIN-879 A4a)

`scripts/auditctl.py` is the single entry point. It wraps the
existing scripts instead of rewriting them:

- `auditctl.py gate <args...>` → `checkpoint_gate.py` unchanged
- `auditctl.py pack <args...>` → `report_pack.py` unchanged
- unified exit-code/JSON contract and direct-invocation
  warnings: see `docs/auditctl-contract.md` (NIN-904);
  `--receipt FILE` persists the fingerprint as evidence
- `auditctl.py preflight ...` → new fail-closed checks, run before
  a phase starts. Exit 0 only when every check passes or is
  explicitly waived; an environment fingerprint (JSON) is always
  printed.

## Preflight checks

1. **reviewer** — reviewer session must be registered
   (`sha256:<12hex>`) and distinct from the author session.
   Missing/malformed/equal refuses to start (seq1: gates skipped,
   no reviewer).
2. **runtime** — running Python major.minor must equal the
   declared `--target-python X.Y`, or `--runtime-waiver TEXT`
   must record an explicit waiver in the fingerprint.
3. **secret-env** — any `*_KEY` / `*_SECRET` / `*_TOKEN`
   environment variable not named via `--allow-env` refuses to
   start (seq2: fake `MCP_API_KEY`). Only names are reported,
   never values.
4. **repo** — the audit clone working tree must be clean; an
   `--original-repo` path that is writable refuses to start
   (audit a clean clone / read-only snapshot, never the original).
5. **evidence** — each `--evidence` file is sampled twice across
   `--append-window` seconds; size/mtime movement means it is
   still being appended and refuses to start (seq2: sealing a
   live file), unless `--snapshot-dir` snapshot-copies it first,
   in which case the sealed copy's sha256 is recorded in the
   fingerprint. Symlinks and missing files refuse.

## Example

```sh
python3 scripts/auditctl.py preflight \
  --author-session sha256:aaaaaaaaaaaa \
  --reviewer-session sha256:bbbbbbbbbbbb \
  --target-python 3.11 \
  --repo /path/to/clean-clone \
  --original-repo /path/to/original-readonly \
  --evidence /path/to/evidence.log \
  --snapshot-dir /path/to/sealed
```

## Limits

- Session ids prove distinct registered strings, not distinct
  humans/vendors; independence remains a process claim.
- Append detection is a sampling window, not a lock: a writer
  paused longer than the window can still resume after sealing.
  Snapshot-copy is the mitigation, not a guarantee.
- Secret-env scanning is name-based; a secret under an innocuous
  name is invisible to it.
- Runtime check compares major.minor only.

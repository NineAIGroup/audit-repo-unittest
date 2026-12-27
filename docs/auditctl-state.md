# auditctl state machine (A4b, NIN-881)

`scripts/audit_state.py` persists the audit phase state machine
to `<state-dir>/audit-state.json`; `scripts/auditctl.py` is the
single entry point.

Phases, in order: `init discover inventory baseline coverage
mutate checkpoint score pack validate diff anchor`.

## Commands

```bash
scripts/auditctl.py init     --state-dir .audit-state   # idempotent
scripts/auditctl.py status   --state-dir .audit-state
scripts/auditctl.py begin    baseline --state-dir .audit-state
scripts/auditctl.py complete baseline --state-dir .audit-state \
    --evidence baseline.json
scripts/auditctl.py fail     coverage --state-dir .audit-state \
    --reason "coverage tool missing"
scripts/auditctl.py resume   --state-dir .audit-state
scripts/auditctl.py anchor   --state-dir .audit-state   # not_implemented, exit 3
scripts/auditctl.py gate ...   # checkpoint_gate.py pass-through (unchanged)
scripts/auditctl.py pack ...   # report_pack.py pass-through (unchanged)
scripts/auditctl.py discover ...  # audit_discover.py when present (A10)
scripts/auditctl.py adapter ...   # audit_adapter.py when present (A5a)
```

## Guarantees

- **Ordered transitions (NIN-904).** `begin <phase>` refuses
  while any earlier phase is not done; the refused attempt is
  recorded in history. Out-of-order advance is not silent.

- **Append-only ledger.** Every attempt (`started`, `completed`,
  `failed`, `interrupted`, `not_implemented`) is appended to a
  sha256 hash chain. Existing entries are never rewritten; a
  failed or interrupted attempt stays in history forever.
- **Tamper detection.** The file carries a `state_hash` over its
  canonical content and each history entry chains to the
  previous hash. Hand-editing a phase status (or a history
  entry, even with a recomputed outer hash) is detected on
  load: exit 2, state refused.
- **Atomic saves.** Write-temp + fsync + `os.replace`, so a kill
  mid-save cannot tear the ledger.
- **Idempotent.** Re-running `init` returns the existing run and
  does not touch the file. Re-running `complete` on a done phase
  returns `already_done` without re-sealing or appending.
  `resume` with nothing running is a no-op.
- **Resumable.** A phase left `running` by a killed worker is
  marked `failed`/`interrupted` by `resume` (appended, not
  edited), `next_phase` reports the earliest unfinished phase,
  and the phase can be begun again.
- **Honest not_implemented.** A bare phase with no wired
  implementation records a `not_implemented` attempt and exits
  3. Adapters drive real phases with `begin`/`complete`/`fail`.

## Limits

- One writer at a time is assumed; there is no inter-process
  lock. Concurrent writers can lose updates (the hash chain
  still detects a torn or forged file, but not a lost race).
- `discover`/`adapter` delegate only when their modules are in
  the checkout (A10/A5a merge after A4b); before that they exit
  3 with `not_implemented` and record nothing.

# A12 provable-delivery playbook (NIN-892)

Status: **draft, pending Human (陳皮) approval of the persona change.**
Nothing here makes the skill a default persona yet.

## What landed

- `skills/provable-delivery/SKILL.md` — the 03 playbook adopted as a
  loadable skill (frontmatter `name`/`description`), gates wired to
  CP-A..CP-D + handback anchor, deviation tracking for the next
  3 deliveries.
- `templates/handback.md` — handback format with proof-level field.
- `scripts/handback_check.py` — deterministic validator: mandatory
  fields, no placeholders, proof level declared, L1/L2 requires an
  anchor receipt, claim–evidence table with no empty cell,
  deviations need a Deviation/Impact record. Exit 1 lists problems.
- `templates/examples/handback-example.md` — a real small-task demo
  handback (this adoption itself), validated by the checker.

## Demo (reproduce)

```sh
python3 scripts/handback_check.py templates/examples/handback-example.md
# handback OK: proof level L0, 3 claim-evidence row(s)   (exit 0)
python3 scripts/handback_check.py templates/handback.md
# FAIL: placeholder ...                                   (exit 1, by design)
sha256sum skills/provable-delivery/SKILL.md
# must match the bundle sha256 in the example handback
```

## Limits / not yet true

- Persona approval: pending 陳皮. Until then opt-in only.
- Gate enforcement: `checkpoint_gate.py` exists; the A4b
  state-machine entry point (NIN-881) and A8-L1 anchor command
  (NIN-878) are separate PRs. Until they merge, handbacks are L0
  unless an external anchor receipt is attached and named.
- The "next 3 deliveries" deviation tracking starts after adoption;
  no delivery has been tracked yet. Ledger header when created
  (`docs/provable-delivery-adoption.tsv`):
  `date task gates_run gates_skipped deviations_disclosed silent_skips proof_level`

## Pending decisions

1. 陳皮: approve/amend the persona rules as a default skill?
2. After A4b/A8-L1 merge: wire `handback_check` into the checkpoint
   advance path so CP-D refuses an incomplete handback.

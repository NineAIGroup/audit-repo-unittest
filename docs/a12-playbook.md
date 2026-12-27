# A12 provable-delivery playbook (NIN-892, lite/full follow-up NIN-900)

Status: **draft, pending Human (陳皮) approval of the persona change.**
Nothing here makes the skill a default persona yet; opt-in only.

## What landed

- `skills/provable-delivery/SKILL.md` — the 03 playbook adopted as a
  loadable skill (frontmatter `name`/`description`), gates wired to
  CP-A..CP-D + handback anchor, lite/full scope tiers (NIN-900),
  deviation tracking for the next 3 deliveries. Where the skill,
  persona/AGENTS rules and the CLI disagree, the stricter rule wins.
- `templates/handback.md` — handback format: tier + reason, author,
  reviewer + independence level, task anchor (issue/PR/base/head),
  proof level, cost, decisions with owners, limits.
- `scripts/handback_check.py` — deterministic validator: mandatory
  fields, no placeholders, tier/reviewer/task-anchor/cost/decisions
  well-formed, claim–evidence table with no empty cell, deviations
  either "none" with no records or recorded. Proof level is
  derived, not trusted: L1 requires a local anchor receipt
  (`anchor receipt <path>` in Evidence) that parses, carries schema
  `anchor-receipt/1.0` and proof level L1, whose `bundle_sha256`
  matches Evidence, with at least one external anchor reference;
  a receipt URL alone does not support L1; L2 always fails until an
  L2 receipt schema lands; full tier at L0 fails. `--json` reports
  `derived_proof_ceiling` next to the claimed `proof_level`.
  Exit 1 lists problems.
- `templates/examples/handback-example.md` — a real small-task demo
  handback (this adoption itself, lite tier), validated by the checker.
- `docs/provable-delivery-adoption.tsv` — 3-delivery tracking ledger,
  header only, **0/3** recorded (see below).

## Scope tiers

- **lite** — small, reversible, internal tasks: handback format +
  claim–evidence + mandatory limits; L0 acceptable but labelled;
  reviewer may be none, labelled.
- **full** — audits and external, irreversible, money or privacy
  tasks: all checkpoint gates + handback + external anchor, proof
  level L1 or above, reviewer independence at least `session`,
  reviewer ≠ author.
- The tier follows the nature of the task, not agent convenience.
  Downgrading a full task to lite is a recorded deviation with the
  accepting owner named, never a silent choice.

## Demo (reproduce)

```sh
python3 scripts/handback_check.py templates/examples/handback-example.md
# handback OK: proof level L0 (derived ceiling L0), 4 claim-evidence row(s)   (exit 0)
python3 scripts/handback_check.py templates/handback.md
# FAIL: placeholder ...                                   (exit 1, by design)
sha256sum skills/provable-delivery/SKILL.md
# must match the bundle sha256 in the example handback
python3 -m unittest scripts.test_handback_check
# negative cases: L1 without a verifying receipt, L2 claim,
# full tier at L0, deviations-none-with-records, ... all fail
```

## Wiring status / limits

- Persona approval: pending 陳皮. Until then opt-in only, not a
  default skill. Live-session loading (skill actually loaded and
  followed on a real task) is not yet verified; frontmatter parse
  in tests does not prove it.
- Gate enforcement: `checkpoint_gate.py` exists; the A4b
  state-machine entry point (NIN-881) merged in PR #29 (merge
  `a97b6de`) and the A8-L1 anchor command (NIN-878) merged in
  PR #20 (merge `4f2c8a2`). Handbacks can therefore carry a real
  L1 anchor receipt from `auditctl anchor` (see `docs/anchor-l1.md`).
  Remaining wiring: `handback_check` does not run inside the CP-D
  advance path (`auditctl` has no handback reference), so CP-D does
  not yet machine-refuse an incomplete handback; running the
  checker is a manual step. Comparing a receipt against its
  external anchor host remains a human step.
- L2 (trusted timestamp + signatures) is design only (NIN-894);
  the checker rejects L2 claims until an L2 receipt schema lands.
- The "next 3 deliveries" tracking has started but no delivery has
  been counted yet: `docs/provable-delivery-adoption.tsv` carries
  only the header
  `date task tier gates_run gates_skipped deviations_disclosed silent_skips proof_level reviewer_independence`
  (tab-separated). The first row is recorded at the first real
  delivery after the NIN-900 follow-up merges — not retroactively
  for the demo, and not for the merge itself. Deviation rate =
  deliveries with ≥1 disclosed deviation / deliveries; silent-skip
  rate = silent skips / gates that should have run, target zero.

## Pending decisions

1. 陳皮: approve/amend the persona rules as a default skill?
   (Owner: 陳皮; until decided, draft/opt-in stands.)
2. Wire `handback_check` into the checkpoint advance path so CP-D
   refuses an incomplete handback.
3. Verify live-session loading on a real task, then record the
   next 3 deliveries in the adoption ledger (currently 0/3).

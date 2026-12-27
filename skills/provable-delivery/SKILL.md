---
name: provable-delivery
description: "Deliver a task (code, report, research, ops, audit) with self-verifying evidence: pre-registered thresholds, checkpoint gates CP-A..CP-D, claim-evidence table, mandatory limits, handback format with proof level L0/L1/L2. Use only when there is a deliverable the receiver must be able to check without trusting the agent: lite tier for small, reversible, internal tasks; full tier for audits and external, irreversible, money or privacy tasks. Do not use for trivial chat or pure Q&A with no deliverable."
status: DRAFT-PENDING-PERSONA-APPROVAL
---

# Provable delivery (A12, NIN-892; lite/full follow-up NIN-900)

> **Status: DRAFT, pending Human (陳皮) approval of the persona change.**
> Until approved this skill is opt-in reference material, not a default
> persona. Adopted from `03-provable-delivery-playbook.md` (飛比同學,
> NIN-876 attachment). Where this skill, the persona/AGENTS rules and
> the CLI disagree, the stricter rule wins.

The agent does not ask to be trusted; it hands over evidence that can
be checked in its absence.

## Scope tiers: lite / full

The tier is chosen by the nature of the task, not by what is
convenient for the agent. The handback records the tier and the
reason (`Tier: lite|full — reason: ...`). Downgrading a task that
meets the full criteria to lite is a deviation: record the reason
and the owner who accepted the downgrade in the handback
(Deviations + Decisions needed); never downgrade silently.

| | lite | full |
|---|---|---|
| For | Small, reversible, internal tasks | Audits; external, irreversible, money or privacy tasks |
| Minimum | Handback format + claim–evidence table + mandatory limits | All checkpoint gates CP-A..CP-D + handback + external anchor |
| Proof level | L0 acceptable, but labelled L0 | L1 or above; L0 fails the checker |
| Reviewer | May be `none`, labelled as such (`independence: none, lite L0`) | Required, independence at least `session`, reviewer ≠ author |
| Cost | Field required; `not_checked (reason)` acceptable | Field required; ledger reference expected, `not_checked (reason)` only with the reason stated |

Full-tier friction on every small task does not produce compliance;
it produces silent skipping — the exact failure this playbook exists
to eliminate. Lite is the honest floor, not an exemption: every
lite handback still carries claims, evidence, limits, cost and
decisions fields, and still says what was not checked.

## Non-negotiable rules

1. **No evidence, no claim.** Every material claim pairs with one of:
   artifact path + sha256, command + exit code + output excerpt, or
   source + verbatim citation. Bare "done / fixed / verified / passed"
   is banned.
2. **Register before counting.** Thresholds, scope, denominators and
   success criteria are written down at plan time, before results.
   Moving a threshold after seeing results is a recorded deviation.
3. **Gates block; they are not decoration.** A failed/pending gate
   blocks the next phase. A skipped gate is recorded FAIL/deviation,
   never repainted PASS afterwards. Retrospective review describes
   history; it cannot turn history into PASS.
4. **Content verdict ≠ formal verdict.** "The work looks right" and
   "the process proof is complete" are two sentences; report both.
   A formal PASS computed by your own tool is internal consistency
   until externally anchored; label it so.
5. **Numbers are recomputed, not copied.** Headline numbers are
   recomputed at handback from packed evidence. A number that cannot
   be recomputed from the pack does not enter the headline.
6. **Single-count ledger.** Each defect/deduction/credit counts once,
   in one named category.
7. **Deviations are disclosed at delivery, not buried.** Failed
   attempts, environment contamination, skipped steps, stale text,
   unverified scope: named, with impact. A disclosed deviation is
   acceptable; a hidden one ends trust.
8. **Limits section is mandatory.** What was not checked, what the
   proof does not cover, what would change the conclusion.
   `not_checked` is a valid result; guessing is not.
9. **Deterministic work is not done by the LLM.** Counting, hashing,
   timing, parsing, validating, arithmetic: CLI/script, command
   recorded. The agent supplies judgement and says where it did.
10. **Originals are read-only.** Work in a sandbox/copy; when touching
    someone else's repo/data/near-production state, prove the
    original is unchanged (before/after manifest or hash).
11. **Reviewer ≠ author.** Independent review is at least a different
    session; high stakes means different key/model. The handback
    names the reviewer and states the independence level honestly
    (`Reviewer: <identity> (independence: none|session|model|vendor|human)`);
    `none` is only acceptable at lite tier, labelled. Full tier
    requires independence at least `session` and reviewer ≠ author.
12. **Anchor before claiming done.** The delivery bundle hash goes
    somewhere the author cannot rewrite (issue comment, another git
    repo, timestamp authority) before completion is claimed. Page one
    states the proof level: L0 self-reported, L1 external anchor,
    L2 trusted timestamp + signatures. The claimed level must not
    exceed the ceiling derived from the evidence: an L1 claim needs
    a parseable local anchor receipt whose bundle hash matches (see
    Handback format); L2 is design-only (NIN-894) and must not be
    claimed until an L2 receipt schema lands.

## Gates wired to auditctl checkpoints

```text
Plan ──CP-A──▶ Setup ──CP-B──▶ Core ──CP-C──▶ Deliverable ──CP-D──▶ Handback + Anchor
        │              │              │                 │
        └─ gate FAIL/PENDING blocks advance; deviations recorded, never erased
```

| Phase | Gate | Evidence frozen at the gate | Checklist |
|---|---|---|---|
| Plan | CP-A | Task restatement, in/out of scope, pre-registered thresholds + success criteria, risks, fallbacks, target proof level | requirement_coverage, safety, gate_placement, fallbacks |
| Setup | CP-B | Environment fingerprint (runtime vs target), clean-env proof (secret-like vars narrowed to allowlist), sandbox/original manifests, tool identity (name, version, commit, hash), reviewer registered ≠ author | clean_tree, manifests, pins, script_review, isolation |
| Core | CP-C | Raw outputs, logs, artifacts, decision snapshots frozen as made (never seal a still-appending file; snapshot-copy, seal the copy). Deviations recorded when they happen, corrections with rerun evidence | results_recomputed, negative_checks_run, mutation restore proofs, deviations disclosed |
| Deliverable | CP-D | Final artifacts, human/machine consistency (report vs JSON vs dashboard), evidence completeness (every headline claim has a packed-evidence pointer), limits, stale-text sweep | numbers_recomputed, human_machine_agree, evidence_paths, original_untouched, limits |
| Handback | anchor | Bundle = artifacts + evidence + checkpoint bundle + anchor receipt | handback format below, validated by `scripts/handback_check.py` |

Reviewer confirms at CP-A that executing the plan would actually
prove the claim, recomputes headline numbers from evidence at CP-C
(not from the draft), and records the verdict before the delivery
timestamp at CP-D. Delivery happens after CP-D, never before.
Lite-tier tasks do not run the checkpoint gates; they record
`gates_run`/`gates_skipped` honestly in the adoption ledger instead
of pretending the gates ran.

Checkpoint enforcement today: `scripts/checkpoint_gate.py` (via
`auditctl gate`) records CP-A..CP-D; `auditctl preflight` (A4a)
blocks setup failure modes. The state-machine/idempotent entry point
(A4b, NIN-881) merged in PR #29 (merge `a97b6de`) and the external
anchor command (A8-L1, NIN-878) merged in PR #20 (merge `4f2c8a2`),
so a handback can now carry a real L1 anchor receipt produced by
`auditctl anchor` (see `docs/anchor-l1.md`). What is **not** wired
yet: `handback_check` does not run inside the CP-D advance path, so
nothing machine-refuses an incomplete handback at CP-D; running the
checker is still a manual step. Do not claim L1 without a receipt,
and never claim L2 (design only, NIN-894).

## Handback format (mandatory fields)

```text
Delivered: <what>
Tier: lite|full — reason: <why this tier, by task nature>
Author: <identity>
Reviewer: <identity> (independence: none|session|model|vendor|human)
Task anchor: issue <ID or URL> · PR <#n or URL, or none (reason)> · base <sha> · head <sha>
Verdict: <content verdict> / Formal: <gate result, proof level L0|L1|L2>
Evidence: <pack path or URL> · bundle sha256 <hash> · anchor receipt <local receipt path> (or: anchor none (L0))
Key numbers: <recomputed, each traceable to packed evidence>
Cost: <duration/tokens/money + ledger reference, or not_checked (reason)>
Deviations: <none | list with impact>
Decisions needed: <none | decision (owner: <name>); ...>
Not checked / limits: <list>
Next action needed from you: <none | specific action>
```

Field notes:

- **Task anchor** pins the task and versions: issue, PR, base and
  head commit. Tool identity (name, version/commit, hash — A7) is
  cited in Evidence or the claim–evidence table.
- **Evidence / anchor receipt:** an L1 claim must name a *local*
  receipt file (`anchor receipt <path>`, resolved relative to the
  handback file's directory, then the working directory). The
  checker parses it and verifies schema `anchor-receipt/1.0`,
  receipt proof level L1, receipt `bundle_sha256` equal to the
  Evidence bundle sha256, and at least one external anchor with a
  non-empty reference. A receipt URL alone cannot be verified
  offline and does not support an L1 claim: attach the receipt
  file or claim L0. Comparing the receipt against the external
  anchor host itself remains a human step (the receipt names where
  to look).
- **Cost:** cite the cost/duration ledger when one exists; when
  there is no data write `not_checked (reason)`. Never leave it
  blank and never estimate silently.
- **Decisions needed** is separate from Next action: list decisions
  not yet taken, each with its owner. Never write a Human decision
  as already decided; if it is decided, cite where.
- **Deviations:** `Deviations: none` with Deviation records present
  is a contradiction and fails the checker, as does listing
  deviations without a Deviation/Impact record.

Template: `templates/handback.md`. Machine check:
`python3 scripts/handback_check.py <handback.md>` — exit 0 only when
every field is present and non-placeholder, tier/reviewer/task
anchor/cost/decisions fields are well-formed, the claimed proof
level does not exceed the ceiling derived from the anchor receipt
(L0 without a valid receipt, L1 with one, L2 never yet), full tier
is not claimed at L0, and the claim–evidence table has no empty
evidence cell. `--json` reports `derived_proof_ceiling` next to the
claimed `proof_level`.

## Claim–evidence table (every material delivery)

| Claim | Evidence | How to check without me |
|---|---|---|
| Tests pass | baseline log, exit 0, counts | rerun the packed command |
| Original untouched | before/after manifest, empty diff | compare packed hashes |
| Finding F-x is real | probe script + output | run the probe, observe failure |
| Gate CP-C passed | bundle record + reviewer identity | validate pack + anchor receipt |

A claim with an empty evidence cell is deleted or demoted to an
opinion, labelled as opinion with a confidence level.

## Deviation record format

```text
Deviation: <what happened, when, which phase>
Impact: <which results it could affect>
Correction: <rerun / restart / accept with reason>
Evidence: <where the failed attempt is preserved, hash>
```

Failed attempts are preserved as-is. Cleaning up history is forgery.

## Applying it beyond audits

- **Code change:** plan = acceptance criteria; setup = branch +
  clean tree + tool versions; core = implementation + tests +
  negative test (break it, watch it fail); deliverable = diff, test
  log, limits (untested paths); anchor = PR/commit hash in the
  handback.
- **Research/report:** plan = question + source criteria; setup =
  frozen source list; core = cited notes; deliverable = claims table
  with a source per claim; limits = what the sources cannot establish.
- **Ops/config:** plan = change + rollback; setup = current-state
  snapshot hash; core = apply in sandbox/dry-run first; deliverable =
  before/after diff + verification command output; anchor = ticket
  comment with hash.

## Deviation tracking for the next 3 deliveries

Tracking has started: `docs/provable-delivery-adoption.tsv` exists
with its header and **0 of 3** deliveries recorded. The first row is
recorded at the first real delivery after this follow-up merges —
not retroactively for the demo, and not for the merge itself.
Each of the next 3 real deliveries records one row: date, task,
tier, gates run, gates skipped, deviations disclosed, silent skips
found later, proof level, reviewer independence. The tier and
reviewer-independence columns exist so lite/full friction and
reviewer honesty are visible in the same ledger as the deviation
counts, not reconstructed from memory afterwards.
Deviation rate = deliveries with ≥1 disclosed deviation / deliveries.
Silent-skip rate = silent skips / gates that should have run; target
zero. After 3 deliveries, review: recurring deviations tighten
preflight instead of relying on memory.

## Adoption checklist

- [ ] Persona change approved by Human (陳皮) — **pending**; draft/opt-in until then
- [ ] Playbook loaded as the delivery-task skill in a live session and
      followed on a real task (frontmatter parse alone does not prove this)
- [x] `auditctl` state-machine wiring (A4b, NIN-881) merged — PR #29
- [x] Anchor command (A8-L1, NIN-878) merged — PR #20; handbacks can claim L1 with a receipt
- [ ] `handback_check` wired into the CP-D advance path
- [ ] Next 3 deliveries use the handback format and are tracked above (0/3)

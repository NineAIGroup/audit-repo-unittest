# "The tool is proven" — definition check (NIN-895, updated NIN-903)

Snapshot: main `f946c90` (2026-12-25). This is a point-in-time
check against the definition at the end of
02-actionable-recommendations. **Re-verify every row before
quoting this file** — rows change as evidence lands. No evidence,
no claim: a row without the required evidence is not marked met.
NIN-903 is a wording update only (A1b has merged, see below);
the verdict is unchanged.

## Verdict

**NOT MET — not proven yet.** Accurate description remains:
**POC proven useful on one Python/pytest repo; reliability and
generality under test** — with generality evidence now partially
in (A3), and discrimination/operator-independence still
outstanding. A1b merging does not change this: its result is
still provisional (see A1 row).

## Check table

| Definition item | Status at snapshot | Evidence |
|---|---|---|
| A1 controls separate weak/strong | NOT MET (provisional) | Weak/strong controls with 10 planted defects merged (PR #17, planted list still pending human confirmation); discrimination audit A1b merged (PR #21, merge `b8229ee`, 2026-12-24) but its result is explicitly provisional — merge is not proof. It does not count toward this row until the rubric is frozen, the planted list is human-confirmed, and A1 is rerun (see order below) |
| A2 blind rerun within tolerance | NOT MET | Protocol + freeze/diff harness merged (PR #16, `docs/a2-blind-rerun-protocol.md`); second operator not yet assigned, no rerun, no freeze anchor, no diff |
| A3 two non-pytest suites, config only | MET for the two proof suites | node:test proof merged (PR #15, `evals/nonpython-node/`); no-framework script-harness proof merged (PR #18, `evals/script-harness/`). Scope: those two shapes only, not "any framework" |
| A6 negative tests all green | MET | Negative/golden tests + CI + coverage gate merged (PR #13); CI on main `0cd7727` completed success |
| Every delivery has an A8-L1 anchor | PARTIAL | Anchor tool merged (PR #20, `docs/anchor-l1.md`, `scripts/anchor.py`); "every delivery anchored" is a practice claim with no delivery log yet proving it |
| Last 5 runs zero silent process deviation | NOT MET / NO EVIDENCE | No delivery/run log recording gate/deviation status exists in the repo yet; absence of records is not zero deviations. Streak definition below; counting starts from the log's start date, no backfilling |

## What changed since the 01 assessment (2026-12-24)

- Tool identity pinned into bundles (A7, PR #12), auditctl
  preflight (A4a, PR #14), negative tests + CI (A6, PR #13):
  the 01 claim "the tool has no tests" is stale.
- A8-L1 external anchor exists (PR #20): forgery resistance is
  now L1-capable, still not L2 (no trusted timestamp/signature).
- A3 proofs (PR #15, #18) narrow the generality gap to
  "two non-pytest shapes proven", not closed.
- A1b discrimination audit merged (PR #21) but provisional: the
  earlier pre-merge wording is stale, and merge alone does not
  close the discrimination gap.
- Still open from 01: discrimination proof (A1 rerun under a
  frozen rubric with a human-confirmed planted list), operator
  independence (A2 run), score calibration (A9 rubric draft,
  PR #19, pending human approval — not frozen), checklist
  semantic truth.

## Evidence order to change the verdict

The verdict stays NOT MET until the following land **in this
order**; later steps do not count if an earlier one is missing:

1. **Freeze the rubric.** The A9 score rubric (PR #19 draft) must
   be human-approved and frozen before any rerun counts; no
   adjusting thresholds after seeing results.
2. **Human-confirm the planted-defect checklist, then rerun A1.**
   Weak/strong controls rerun under the frozen rubric; separation
   must meet the A1 tolerances. The provisional A1b result is
   superseded by this rerun, not retroactively upgraded.
3. **A2 blind rerun.** Assigned second operator, blind to the
   first run; publish freeze anchor + classified diff within
   tolerance (or publish the FAIL honestly).
4. **Delivery/run log + L1 anchor.** Every delivery anchored at
   A8-L1, with a log recording anchor receipt and gate/deviation
   status per run.
5. **Streak: 5 consecutive runs with zero silent deviations**
   (definition below). Only then update this file and README
   together, en+zh.

A8-L2 (trusted timestamp/signature) does **not** block this
mainline: L1 anchoring is the requirement above; L2 remains a
separate hardening track.

### Streak definition (step 5)

- Only **real audits** count toward the 5. Control, synthetic,
  demo, or test runs do not count.
- A **disclosed** deviation does not break the streak, but it is
  recorded in the log and counts toward the deviation rate,
  which must be reported alongside the streak.
- A **silent** deviation (found later, not disclosed at the time)
  breaks the streak; the count restarts.
- Counting starts from the **log's start date**. Runs before the
  log existed cannot be backfilled into the streak.

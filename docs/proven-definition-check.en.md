# "The tool is proven" — definition check (NIN-895)

Snapshot: main `0cd7727` (2026-12-25). This is a point-in-time
check against the definition at the end of
02-actionable-recommendations. **Re-verify every row before
quoting this file** — several items were in open PRs at snapshot
time and rows change as they merge. No evidence, no claim: a row
without merged evidence is not marked met.

## Verdict

**Not proven yet.** Accurate description remains: **POC proven
useful on one Python/pytest repo; reliability and generality
under test** — with generality evidence now partially in (A3),
and discrimination/operator-independence still outstanding.

## Check table

| Definition item | Status at snapshot | Evidence |
|---|---|---|
| A1 controls separate weak/strong | NOT MET (in progress) | Weak/strong controls with 10 planted defects merged (PR #17, planted list pending human confirmation); discrimination audit A1b still in open PRs (#21, #26), not in main |
| A2 blind rerun within tolerance | NOT MET | Protocol + freeze/diff harness merged (PR #16, `docs/a2-blind-rerun-protocol.md`); second operator not yet assigned, no rerun, no freeze anchor, no diff |
| A3 two non-pytest suites, config only | MET for the two proof suites | node:test proof merged (PR #15, `evals/nonpython-node/`); no-framework script-harness proof merged (PR #18, `evals/script-harness/`). Scope: those two shapes only, not "any framework" |
| A6 negative tests all green | MET | Negative/golden tests + CI + coverage gate merged (PR #13); CI on main `0cd7727` completed success |
| Every delivery has an A8-L1 anchor | PARTIAL | Anchor tool merged (PR #20, `docs/anchor-l1.md`, `scripts/anchor.py`); "every delivery anchored" is a practice claim with no delivery log yet proving it |
| Last 5 runs zero silent process deviation | NOT MET / NO EVIDENCE | No run log recording gate/deviation status for the last 5 executions exists in the repo; absence of records is not zero deviations |

## What changed since the 01 assessment (2026-12-24)

- Tool identity pinned into bundles (A7, PR #12), auditctl
  preflight (A4a, PR #14), negative tests + CI (A6, PR #13):
  the 01 claim "the tool has no tests" is stale.
- A8-L1 external anchor exists (PR #20): forgery resistance is
  now L1-capable, still not L2 (no trusted timestamp/signature).
- A3 proofs (PR #15, #18) narrow the generality gap to
  "two non-pytest shapes proven", not closed.
- Still open from 01: discrimination (A1b), operator independence
  (A2 run), score calibration (A9 draft, pending human approval),
  checklist semantic truth.

## To close this definition

1. Merge A1b with weak/strong separation at the A1 tolerances and
   human-confirmed planted list.
2. Run A2 with an assigned second operator; publish freeze anchor
   + classified diff within tolerance (or publish the FAIL).
3. Keep a delivery/run log (anchor receipt + gate/deviation
   status per run) until 5 consecutive runs show zero silent
   deviations; then update this file and README together, en+zh.

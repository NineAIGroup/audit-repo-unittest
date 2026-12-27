# A9 score rubric (NIN-891, revised NIN-899) — 0.1-draft

Status: **draft for human approval, merged as a draft.**
Rubric version `auditor-score/0.1-draft` (陳皮 2026-12-25
confirmed following 飛比同學's NIN-898 recommendations). It
becomes `1.0` only after 陳皮 approves the weights/bands as a
starting point. `calibration_status` stays `uncalibrated`:
approving the rubric and calibrating it are two separate
decisions, and the draft label exists so nobody reads 0.1-draft
as a stable, approved standard. The template filename stays
`templates/score-rubric.v1.json` because docs/tests/code
already reference it; the `rubric_version` field inside is
authoritative.

## What changed

- `templates/score-rubric.v1.json`: versioned rubric config
  (`auditor-score/0.1-draft`) — categories/weights/bands/caps
  carried over unchanged from the provisional model in
  `templates/examples/audit-summary.json`, plus a per-category
  deduction/anchor table (rule id, points cap, what ~80 and
  ~50 look like).
- `scripts/score_rubric.py`: the only place score arithmetic
  happens. The agent no longer supplies a bare category pct;
  it fills a deduction ledger per category and the CLI computes
  `pct = max(0, 100 - sum(deduction points))`. This is the
  `auditctl score` computation as a standalone module; wiring
  it as an auditctl subcommand follows the A4b state machine
  landing (kept separate to avoid conflicting edits to
  `auditctl.py`).
- `scripts/report_score_check.py`: human-report checker (see
  Rules).

## Rules

- Pre-register `rubric_version` + thresholds at plan stage
  (CP-A evidence), before counting. Input scored under a
  different version is refused, not silently rescored.
- Category pct comes only from the deduction ledger: each
  deduction names a rule from the category's table, points
  within that rule's cap, and an evidence reference. Unknown
  rules, over-cap points, missing evidence and bare pct/points
  are refused. Two operators can still disagree, but only
  through recorded deductions that a reviewer can recompute.
- A category that was not checked is declared
  `not_checked` with a reason. Output is then
  `score_status: incomplete`, overall and band are null, the
  excluded categories and reasons are listed, and the
  denominator is **never silently renormalised** — an
  incomplete score is not comparable to a complete one, and
  nobody is forced to invent a pct.
- `open_p0` and `ci_present` are derived from evidence
  (findings with severity P0 + status open; non-empty
  ci_evidence), not trusted as self-reported booleans.
  Caller booleans contradicting the derivation are refused.
  Evidence references are strings or `{ref, sha256?, path?}`;
  a supplied local path must exist and match its sha256.
  References without a path are recorded, not verified
  against a pack — that binding is A11 scope.
- Report first page leads with **rating label + findings**.
  The numeric score is secondary/appendix, always labelled
  with rubric version + calibration status on the same line,
  never in the headline, never a gate basis.
  `report_score_check.py` enforces this on human reports
  while calibration is incomplete, and flags cross-repo
  comparison claims. It is regex over text lines, not
  semantic proof: unrecognised score shapes, scores split
  across lines, or scores rendered only in images are not
  caught.
- Single-count ledger: each fact deducted in one category
  only. Categories share evidence and are not independent
  confirmations — coverage, mutation_guarding and
  test_quality in particular overlap heavily, so the six
  categories must not be described as six independent pieces
  of evidence.
- `documentation_gate_honesty` deliberately has a double
  role: gate-critical (below 50% caps gate readiness),
  excluded from suite quality (not a property of the test
  suite), and counted in overall (a property of the audit
  deliverable). Intentional, not a bug.
- Caps (open P0 / gate-critical category < 50% / missing CI)
  set gate readiness `not_ready` regardless of the number.

## Arithmetic separation checks (synthetic, not calibration)

| Point | Source | Overall | Band |
|---|---|---|---|
| Packaged example (atcp-poc-shaped) | `templates/examples/audit-summary.json` points 19/23/13/17/3/5, expressed as deduction ledgers | 80.0 (suite 85.6) | Useful with important gaps |
| Synthetic weak | invented pcts 40/30/50/35/40/30 | < 60 | Weak or below |
| Synthetic strong | invented pcts 95/92/90/90/90/85 | ≥ 90 | Strong |

The synthetic points only prove the arithmetic separates
inputs that far apart. They are **not** A1 control audits and
not calibration.

## Calibration procedure and ceiling

Weak / strong / atcp-poc are three sanity anchors, not
statistical calibration. Procedure: freeze this draft →
pre-register the expected separation (A1 tolerances: weak at
least two bands lower, ≥8/10 planted defects reported, false
positives ≤1 per control) → score the three points under the
frozen rubric → any weight change is a new rubric version
with reasons, old scores retained and never rewritten.
After the three points, `calibration_status` may rise at
most to `anchored-provisional`; it must not jump straight to
`calibrated` (the CLI refuses `calibrated` in this draft).
Real calibration needs more repos. Until then the number
must not carry decision weight or cross-repo comparisons.

## Pending 陳皮 decisions

- [ ] Approve / amend weights, bands, caps, gate-critical set
      (approval promotes 0.1-draft to 1.0; calibration status
      is unaffected).
- [ ] Approve demoting the numeric score below
      rating+findings on page one (headline rule above).
- [ ] After A1b: record the three anchor points; only then
      may `calibration_status` move, at most to
      `anchored-provisional`, in a new rubric version.

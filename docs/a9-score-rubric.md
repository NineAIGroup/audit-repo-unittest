# A9 score rubric (NIN-891) — DRAFT pending 陳皮批

Status: **draft for human approval.** Rubric changes are a Human
decision (02, A9). Nothing here is approved, and the score stays
`calibration_status: uncalibrated` until 陳皮 approves the rubric
and real calibration points are recorded.

## What changed

- `templates/score-rubric.v1.json`: versioned rubric config
  (`auditor-score/1.0`) — categories/weights/bands/caps carried
  over unchanged from the existing provisional model in
  `templates/examples/audit-summary.json`, now in one config file
  instead of prose + example JSON.
- `scripts/score_rubric.py`: the only place score arithmetic
  happens. The agent supplies per-category pct/points **with an
  evidence reference**; the CLI recomputes overall, suite quality
  (excludes `documentation_gate_honesty`), band, and cap-triggered
  gate readiness from packed inputs alone. This is the
  `auditctl score` computation as a standalone module; wiring it
  as an auditctl subcommand follows the A4b state machine landing
  (kept separate to avoid conflicting edits to `auditctl.py`).

## Rules

- Pre-register `rubric_version` + thresholds at plan stage (CP-A
  evidence), before counting. Input scored under a different
  version is refused, not silently rescored.
- Report first page leads with **rating label + findings**. The
  numeric score is secondary/appendix, always labelled with
  rubric version + calibration status, never a gate basis.
- Single-count ledger: each fact deducted in one category only.
- Caps (open P0 / gate-critical category < 50% / missing CI) set
  gate readiness `not_ready` regardless of the number.

## Calibration points (honest state)

| Point | Source | Overall | Band |
|---|---|---|---|
| Packaged example (atcp-poc-shaped) | `templates/examples/audit-summary.json` points 19/23/13/17/3/5 | 80.0 (suite 85.6) | Useful with important gaps |
| Synthetic weak | invented pcts 40/30/50/35/40/30 | < 60 | Weak or below |
| Synthetic strong | invented pcts 95/92/90/90/90/85 | ≥ 90 | Strong |

The synthetic points only prove the arithmetic separates inputs
that far apart. They are **not** A1 control audits. Real
calibration needs A1b weak/strong control results plus atcp-poc
scored under the frozen rubric; until then the number must not
carry decision weight or cross-repo comparisons.

## Pending 陳皮 decisions

- [ ] Approve / amend weights, bands, caps, gate-critical set.
- [ ] Approve demoting the numeric score below rating+findings on
      page one (headline rule above).
- [ ] After A1b: record real calibration points; only then may
      `calibration_status` change, in a new rubric version.

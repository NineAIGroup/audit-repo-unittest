# A9 score rubric (NIN-891) — DRAFT, pending approval + calibration

**Status: draft.** Rubric `templates/score-rubric.v1-draft.json`
v1.0.0-draft is **pending Human (陳皮) approval** and
**uncalibrated**. A1 weak/strong control results (NIN-888/889) do
not exist yet, so no calibration claim is made. Until both land,
the numeric score stays an appendix index, never a gate basis —
which is also the demotion A9 asks for if calibration fails.

## What landed

- Versioned rubric config: six categories/weights and status
  thresholds carried over from existing audit-summary practice
  (20/25/15/20/10/10; pass ≥80, warn ≥50), cap rules (open P0 or
  documentation/gate-honesty fail ⇒ not_ready), draft grade bands,
  front-page rule, pre-registration rule (rubric version recorded
  at CP-A before counting).
- `scripts/score_rubric.py` — agent supplies category evidence
  (pct or points + evidence_refs); CLI does all arithmetic:
  - `validate-rubric` — weights sum 100, bands descend to 0,
    calibrated-without-approver refused.
  - `score --input EVIDENCE.json [--front-page]` — total, suite
    quality (excl. documentation_gate_honesty), draft grade, caps;
    output carries rubric version + calibration status. Missing
    category, missing evidence_refs, or pct/points inconsistency
    (single-count ledger) all fail.
  - `recompute-summary --summary audit-summary.json` — recompute a
    packed summary's declared numbers from its categories.
  - `calibrate --points POINTS.json` — weak/strong/atcp-poc
    separation check; refuses `can_mark_calibrated` for synthetic
    points or without a named approver.

## Demo (reproduce)

```sh
python3 scripts/score_rubric.py validate-rubric
python3 scripts/score_rubric.py recompute-summary \
  --summary templates/examples/audit-summary.json
# overall 80 == 80, suite 85.6 == 85.6, match true (exit 0)
python3 scripts/score_rubric.py calibrate \
  --points templates/examples/score-calibration-synthetic.json
# synthetic weak/strong separate arithmetically;
# can_mark_calibrated: false (synthetic + unapproved)
```

Front-page shape (`score --front-page`): grade + findings first,
score demoted to an appendix line labelled with rubric version and
calibration status.

## Pending decisions / dependencies

1. 陳皮: approve/amend weights, thresholds, grade bands.
2. A1b (NIN-889): real weak/strong category evidence replaces the
   synthetic calibration points; then judge separation — adjust
   rubric or keep score demoted to appendix permanently.
3. Wire as `auditctl score` after A4b (NIN-881) merges, to avoid
   parallel edits to `auditctl.py`; module CLI is the surface now.

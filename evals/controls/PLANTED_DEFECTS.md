# NIN-888 A1a — planted-defect list: Human 已確認 (HUMAN_CONFIRMED)

Status: **HUMAN_CONFIRMED**. 陳皮 confirmed this list as-is on
2026-12-25 via 米米同學 (NIN-905), including the three spec
expectations: D04 unknown currency must error (not silently USD),
D09 `ADMIN` must be accepted, D10 division by zero must error.
The author did not 定完自己考自己 — confirmation came from 陳皮,
not the list author. NIN-889 (A1b) discrimination runs against
this confirmed list.

## Shape

One shared app interface (`app.py`, correct reference), two suites
with identical test names: `weak/test_app.py` (thin asserts) and
`strong/test_app.py` (exact asserts). Each defect in `defects.json`
is an exact-text mutation of `app.py`, applied one at a time to a
disposable copy by `probe.py`.

## The 10 planted defects (confirmed)

| id | defect |
|---|---|
| D01 | auth bypass: empty token accepted |
| D02 | expired token accepted |
| D03 | wrong error code: not-found returns 200 |
| D04 | silent fallback: unknown currency treated as USD |
| D05 | stale cache: invalidate is a no-op |
| D06 | missing alias: alias table not consulted |
| D07 | discount threshold off by one (`>` instead of `>=`) |
| D08 | negative quantity accepted |
| D09 | role check case-sensitive (ADMIN rejected) |
| D10 | division by zero returns 0 silently |

## Evidence

`python3 evals/controls/probe.py` (exit 0) regenerates
`evidence/probe-table.{md,json}`: baseline both suites green on the
correct app; per defect, weak green (missed) / strong red (caught).

## Limits

- Synthetic toy app; defects are single-line mutations, not realistic
  multi-file bugs. Discrimination on this shape does not by itself
  prove discrimination on real repos (that is NIN-889 + later work).
- List human-confirmed 2026-12-25 (above); changing a defect now
  means a new list version and a fresh confirmation, not an edit
  in place. The run is still non-blind (same author; blind run
  is NIN-890/A2).

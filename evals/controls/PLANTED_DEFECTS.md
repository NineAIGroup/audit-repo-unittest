# NIN-888 A1a — planted-defect list: 待 Human 確認 (PENDING)

Status: **PENDING_HUMAN_CONFIRMATION**. This list is *not* final and
must not be treated as approved. Per the issue, it goes via 米米同學
to 陳皮 / 飛比同學 for human confirmation before it counts as 定版 —
the author does not 定完自己考自己. NIN-889 (A1b) depends on this
confirmation as well as on this PR.

## Shape

One shared app interface (`app.py`, correct reference), two suites
with identical test names: `weak/test_app.py` (thin asserts) and
`strong/test_app.py` (exact asserts). Each defect in `defects.json`
is an exact-text mutation of `app.py`, applied one at a time to a
disposable copy by `probe.py`.

## The 10 planted defects (proposed)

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
- List pending human confirmation (above); defects may be replaced.

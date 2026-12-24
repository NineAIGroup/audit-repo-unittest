# A13+A14 repeatability + cost accounting (NIN-893)

Two accounting tools, separate commits, one PR. Both fail closed:
unknown is `not_checked` with a reason or an error, never zero.

## A13 — `scripts/repeatability.py`

Input: ≥2 baseline repeat runs (outcome, warnings count, order
normal/shuffled/parallel, optional flaky test list), warnings
budget previous/current, fresh-clone setup result, and two
headline records for an unchanged repo.

Output/checks: flakiness rate (runs differing from the modal
outcome or listing flaky tests), warnings series + trend, budget
ratchet (current ≤ previous; raising the budget FAILs), warnings
within budget, fresh-clone `pass`/`fail`/`not_checked`+reason,
headline identical or every differing field classified
(`flaky`/`warnings`/`setup`/`environment`/`judgement`).

Acceptance mapping: unchanged repo, two audits → identical
headline or classified diff; report carries
flakiness/warnings/setup or `not_checked`+reason.

## A14 — `scripts/cost_ledger.py`

Input: rating, agent operator+model identity (explicit
`unknown` allowed, omission is not), per-stage wall seconds and
optional tokens/cost+currency.

Output: stage table, total wall time, total tokens/cost or
`not_checked` when any stage lacks data (partial totals are never
presented as totals), and a report line putting cost next to the
rating. Mixed currencies and untimed stages are refused.

Acceptance mapping: next seq report shows stage durations + total
cost beside the rating; A1/A2/A3 runs become cost-comparable when
they record the same shape.

## Evidence in this PR

Two consecutive full-suite runs on this branch: 166 tests OK,
exit 0, both runs (wall ≈9s each); repeatability CLI on those
runs → PASS, flakiness 0.0, headline identical, fresh-clone
honestly `not_checked` (worktree, no fresh clone run). Cost CLI
on the same runs → wall 18s, cost `not_checked` (no token data),
not zero.

## Limits

- Tools account; they do not run baselines, shuffle order, or
  clone. Adapters (A5) / auditctl (A4b) feed them.
- Flakiness is outcome-level; per-test flake attribution needs
  adapter output in `flaky_tests`.
- No currency conversion, no cost estimation, by design.

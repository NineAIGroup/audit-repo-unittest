# A2 blind rerun protocol (NIN-890) — protocol + harness, run pending

Status: **the blind rerun has NOT happened.** This document and
`scripts/blind_rerun.py` prepare it. The second operator still has
to be assigned (by 米米同學 / 陳皮; it cannot be the seq2 operator),
and no result in this PR is a blind-rerun result. Dry-run evidence
in the PR used synthetic records only.

## Goal

Measure operator dependence instead of assuming it away: a
different operator/session re-audits `atcp-poc_python311` from the
playbook (`AGENT.md`) only, without reading the seq2 findings
before their own findings are frozen. Then diff findings, rating,
score, and mutation set against seq2.

## Acceptance (02-actionable-recommendations, A2)

- P0/P1 findings overlap ≥ 80%, rating identical, score gap ≤ 5.
- Every non-overlapping finding classified in a short diff record:
  `missed` / `false_positive` / `judgement`.
- Blindness evidence: operator identity, start time, and a
  findings freeze hash that precedes the diff.

Overlap definition used by the harness: Jaccard over P0/P1 finding
keys (|intersection| / |union|); baseline recall is reported
alongside so a reader can apply the other reading.

## Procedure

1. Coordinator assigns the second operator (different session;
   different model/vendor preferred) and records the seq2 operator
   id. The rerun operator gets: this repo at a pinned commit, the
   target repo snapshot, and the playbook. They do **not** get the
   seq2 report, findings, or scores.
2. Operator records `operator_id` and `started_at` before starting,
   runs the audit, and writes findings in the record shape below
   (stable `key` per finding so the diff is mechanical, severity
   P0–P3, rating label, score, mutation ids + results).
3. Before seeing any seq2 material, the operator freezes:
   `python3 scripts/blind_rerun.py freeze --in findings.json --out frozen.json`
   and posts `frozen_at` + `findings_sha256` somewhere they cannot
   later edit (issue comment / PR). That post is the anchor; the
   local file alone is not.
4. Only after the freeze anchor exists does the coordinator diff:
   `python3 scripts/blind_rerun.py diff --baseline seq2.json --rerun frozen.json --seq2-operator <id> --classifications classifications.json --out diff.json`
   Exit 0 only if every tolerance passes. A FAIL is a result, not
   a reason to rerun until it passes; classify and publish it.
5. Publish the pack: frozen record, freeze anchor reference,
   baseline record, diff report, classification notes. Disputes go
   to the human adjudicator named in the plan.

## Record shape

```json
{
  "operator_id": "session-or-person-id (hashed if a session id)",
  "started_at": "2026-12-25T01:00:00+00:00",
  "rating": "Useful with important gaps",
  "score_100": 80,
  "findings": [{"key": "stable-slug", "severity": "P1",
                "title": "..."}],
  "mutations": [{"id": "M1", "result": "KILLED"}]
}
```

## What the harness enforces / does not enforce

Enforces: freeze before diff, hash integrity after freeze, no
re-freeze, operator distinct from seq2, tolerances, classification
completeness, mutation-set diff disclosed.

Does not enforce: actual blindness (procedural — assignment and
access control), finding-key honesty (a coordinator must check the
keys mean the same finding on both sides), or the anchor post
(step 3). A green diff on synthetic records proves the harness
only.

## Pending

- [ ] Second operator assigned (not the seq2 operator).
- [ ] A12 playbook adopted / A11 evidence pack available, per the
      issue dependency note, or an explicit waiver recorded.
- [ ] Real rerun, freeze anchor, diff, classification, pack.
- Until then A2 acceptance is **not met** and must not be claimed.

# A2 blind rerun protocol (NIN-890) — run done, FAIL accepted

Status: **the blind rerun has run and FAILed; the FAIL is
accepted.** Rating was identical, score 78 vs 81, and P0/P1
overlap was Jaccard 40% / baseline recall 50%, below the 80%
tolerance. The follow-up is NIN-912: boundary-probe rows and a
versioned severity anchor in the playbook, plus harness checks
that enforce the new record shape. Nothing in NIN-912 re-grades
that run, moves a tolerance, or claims the FAIL away. Whether
and how to re-validate is 陳皮's decision (options below); there
is no automatic rerun.

## Goal

Measure operator dependence instead of assuming it away: a
different operator/session re-audits `atcp-poc_python311` from the
playbook (`AGENT.md`) only, without reading the seq2 findings
before their own findings are frozen. Then diff findings, rating,
score, and mutation set against seq2.

## Acceptance (02-actionable-recommendations, A2)

- P0/P1 findings overlap ≥ 80%, rating identical, score gap ≤ 5.
- Every non-overlapping finding classified in a short diff record:
  `missed` / `false_positive` / `judgement`, in the classification
  shape below (a `judgement` call must carry its rationale and the
  severity-anchor reference it was graded under).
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
2. Operator records `operator_id`, `started_at` and
   `severity_anchor_version` before starting, runs the audit
   (including the boundary probes in `AGENT.md`, rows recorded in
   the behaviour inventory), and writes findings in the record
   shape below (stable `key` per finding so the diff is
   mechanical, severity P0–P3 graded under the recorded anchor,
   `severity_basis` on every P0/P1 finding, rating label, score,
   mutation ids + results, and a `boundary_probe_attestation`).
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
  "severity_anchor_version": "a2-severity-anchor-v1",
  "boundary_probe_attestation": {
    "entries_checked": 12,
    "classes_probed": ["absent", "explicit_null",
                       "correct_type_empty", "wrong_type_falsy",
                       "wrong_type_truthy", "nested_wrong_shape",
                       "empty_collection", "key_absent",
                       "empty_value", "fallback_exhausted"],
    "evidence_pointer": "behaviour-inventory.md#boundary-probes"
  },
  "findings": [{"key": "stable-slug", "severity": "P1",
                "title": "...",
                "severity_basis": {
                  "damage": "...", "reachability": "...",
                  "evidence_gap": "...",
                  "compensating_guard": "..."}}],
  "mutations": [{"id": "M1", "result": "KILLED"}]
}
```

`boundary_probe_attestation` and `severity_anchor_version` are
part of the frozen payload (inside the freeze hash): editing the
attestation after freeze fails hash verification.
`entries_checked` is the count of structured entry points probed;
`0` is only valid with a non-empty `not_probed_reason` and an
empty `classes_probed`; a positive count requires a non-empty
`classes_probed`, with no duplicates. `classes_probed` entries
come from the fixed class list in `AGENT.md` "Boundary probes"
and list the classes actually probed — a subset is expected,
not the full set; but every trigger shape present in the target
must have probe rows for its corresponding classes in the
inventory. The harness checks the shape of the attestation,
never whether the probes were honest or complete — completeness
is the reviewer's check against the inventory rows, and honesty
stays procedural, like blindness itself. `severity_anchor_version`
in a new record must be the current anchor
(`a2-severity-anchor-v1`); a self-chosen version is refused at
freeze.

Classifications shape (one entry per non-overlapping P0/P1 key):

```json
{
  "some-key": {"class": "judgement",
               "rationale": "why the two grades differ",
               "anchor_ref": "a2-severity-anchor-v1"},
  "other-key": {"class": "missed", "rationale": "not probed"}
}
```

`judgement` requires `rationale` and an `anchor_ref` exactly
equal to the rerun record's `severity_anchor_version` (a
judgement graded under another anchor version counts as
unclassified); `missed` / `false_positive` require `rationale`. A bare legacy
string is still accepted for `missed` / `false_positive` and is
listed in the report as `classifications_legacy_string`; a bare
`"judgement"` string counts as unclassified, because it carries
no anchor reasoning to adjudicate.

Legacy baselines: a baseline missing any of
`boundary_probe_attestation`, `severity_anchor_version`, or a
`severity_basis` on any P0/P1 finding — including a partial-new
baseline carrying only some of them — is legacy. It is still
readable by `diff`; the report marks `baseline_legacy` with
`baseline_legacy_reasons` naming what is missing, and the
`protocol_current` check fails, so the diff result is FAIL even
when every tolerance check passes (the tolerance checks stay
visible separately: "tolerances pass, protocol legacy"). A
legacy baseline can never claim a pass under the new protocol
shape — it is comparison material until a new baseline is
frozen under the new shape. A rerun record, by contrast, must
carry the new fields to freeze at all.

## What the harness enforces / does not enforce

Enforces: freeze before diff, hash integrity after freeze
(attestation and anchor version inside the hash), no re-freeze,
operator distinct from seq2, baseline operator matches the
declared seq2 operator, tolerances, `protocol_current` (a
legacy or partial-new baseline cannot pass), classification
completeness and shape (judgement `anchor_ref` must equal the
rerun anchor version), current-anchor version on new records,
severity-anchor version equality when the baseline carries one,
`severity_basis` present on P0/P1 findings in new records,
attestation coherence (`entries_checked` vs `classes_probed`),
score within 0–100, `started_at` ISO with timezone and not
after `frozen_at`, mutation-set diff disclosed.

Limit, stated not solved: `frozen_at` itself is not inside the
freeze hash, so the local frozen file cannot prove when it was
frozen; the step-3 anchor post (somewhere the operator cannot
later edit) is the time evidence, as before.

Does not enforce: actual blindness (procedural — assignment and
access control), finding-key honesty (a coordinator must check the
keys mean the same finding on both sides), or the anchor post
(step 3). A green diff on synthetic records proves the harness
only.

## Re-validation options (陳皮 decides; no automatic rerun)

- **A (recommended): held-out target.** Freeze a new baseline on
  a target neither operator has audited, under the new record
  shape, then a blind rerun against it. Only this measures
  whether boundary probes + the severity anchor actually raise
  P0/P1 overlap; re-running the known target measures memory of
  the published findings.
- **B: same target, different operator.** Regression evidence
  only — the findings are public to anyone who read the FAIL
  record, so a pass proves little about blindness or recall.
- **C: defer.** The accepted FAIL stands as the A2 result until
  a held-out target is available.

## Pending

- [x] Second operator assigned and blind rerun run: FAIL,
      accepted (rating identical, 78 vs 81, Jaccard 40% /
      recall 50%).
- [ ] NIN-912 playbook + harness changes landed and reviewed.
- [ ] 陳皮 picks re-validation option A, B or C.
- [ ] If A: held-out target chosen, new baseline frozen under
      the new record shape, blind rerun, diff, classification,
      pack.
- Until a re-validation passes, A2 acceptance is **not met**
  and must not be claimed; the accepted FAIL is the result.

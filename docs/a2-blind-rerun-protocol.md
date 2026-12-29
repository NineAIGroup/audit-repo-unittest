# A2 blind rerun protocol (NIN-890) — run done, FAIL accepted

Status: **the blind rerun has run and FAILed; the FAIL is
accepted.** Rating was identical, score 78 vs 81, and P0/P1
overlap was Jaccard 40% / baseline recall 50%, below the 80%
tolerance. The follow-up is NIN-912: boundary-probe rows and a
versioned severity anchor in the playbook, plus harness checks
that enforce the new record shape. Nothing in NIN-912 re-grades
that run, moves a tolerance, or claims the FAIL away. NIN-927
adds an edge-input probe checklist to the playbook and record
shape, makes baseline recall (not Jaccard) the gated overlap
figure at the same 80% (Threshold below), and canonicalises
mutation ids for the diff. The accepted FAIL still stands: under
the recall gate that run is 50% and still FAILs. Whether
and how to re-validate is 陳皮's decision (options below); there
is no automatic rerun.

## Goal

Measure operator dependence instead of assuming it away: a
different operator/session re-audits `atcp-poc_python311` from the
playbook (`AGENT.md`) only, without reading the seq2 findings
before their own findings are frozen. Then diff findings, rating,
score, and mutation set against seq2.

## Acceptance (02-actionable-recommendations, A2)

- P0/P1 baseline recall ≥ 80% (Threshold below), rating
  identical, score gap ≤ 5.
- Every non-overlapping finding classified in a short diff record:
  `missed` / `false_positive` / `judgement`, in the classification
  shape below (a `judgement` call must carry its rationale and the
  severity-anchor reference it was graded under).
- Blindness evidence: operator identity, start time, and a
  findings freeze hash that precedes the diff.

## Threshold: recall primary, Jaccard auxiliary (NIN-927)

The gated figure is baseline recall over P0/P1 finding keys
(|intersection| / |baseline|), check
`p0p1_baseline_recall_ge_80pct`, at the same 80% — the number is
not lowered. Jaccard (|intersection| / |union|), precision
(|intersection| / |rerun|) and the raw counts (baseline, rerun,
intersection, union, missed, extra) are reported as auxiliary
figures, not gated. When the baseline holds fewer than 5 P0/P1
findings the report sets `p0p1_small_denominator`: at that size
one miss moves recall by more than 20 points, so the percentage
is coarse-grained and the raw counts are the honest figure.

Zero-baseline edge: if the baseline holds zero P0/P1 findings,
recall is undefined (0/0) — the report shows
`p0p1_baseline_recall_pct: null` with
`p0p1_baseline_recall_undefined: true`, never 100%, and the
`p0p1_baseline_recall_ge_80pct` check is `false`. The harness
fails closed: such a pair cannot claim a pass, with or without
rerun extras, and whether it is acceptable at all is an
adjudicator decision outside the harness. Raw counts and the
small-denominator flag are still reported.

Why recall, not Jaccard: Jaccard punishes extra findings exactly
as hard as misses. At small denominators that fails a rerun which
found every baseline P0/P1 and raised extra findings that an
adjudicator then classifies as judgement differences — the
opposite of the failure A2 exists to catch (an operator who
misses what the baseline found). Extras are not free: every
non-overlapping key must still be classified, and Jaccard,
precision and raw counts disclose them.

Scenario check (the gate change is not a pass-granting device):

| Baseline P0/P1 | Rerun | Recall | Jaccard | Old gate | New gate |
|---|---|---|---|---|---|
| 4 | 2 of 4 + 1 extra (the accepted FAIL shape) | 50% | 40% | FAIL | FAIL |
| 4 | 4 of 4 + 2 judgement extras | 100% | 66.7% | FAIL | PASS |
| 4 | 3 of 4 | 75% | 75% | FAIL | FAIL |
| 20 | 16 of 20 | 80% | 80% | PASS | PASS |
| 20 | 20 of 20 + 6 judgement extras | 100% | 76.9% | FAIL | PASS |
| 0 | 0 | undefined | undefined | (vacuous) | FAIL (fail-closed) |
| 0 | 1 judgement extra | undefined | 0% | FAIL | FAIL (fail-closed) |

Miss tolerance is unchanged (3/4 still fails; one miss in four
is still too many), and the accepted FAIL still fails. Only the
treatment of adjudicated extras changes.

Anti-gaming limit, stated not solved: a recall-primary gate can
in theory be gamed by over-reporting P0/P1 findings to raise
recall. The mitigations are procedural and disclosure-based —
every extra must be classified with rationale (judgement extras
against the severity anchor), precision/Jaccard/raw counts and
the classification counts (`classification_counts`,
`extra_classification_counts`, `false_positive_extra_count` —
missed / false_positive / judgement / unclassified, with
false-positive extras called out) are printed in the report,
and the adjudicator reviews the extras. The counts are
disclosure only; they do not change the gate.
The harness does not mechanically distinguish a genuine extra
from recall-farming; do not claim it does.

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
   mutation ids + results, a `boundary_probe_attestation`, and
   an `edge_input_checklist` declaring every `edge-input-v1`
   item probed (evidence pointer) or not_applicable (reason)).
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
  "edge_input_checklist": {
    "version": "edge-input-v1",
    "items": [
      {"item_id": "falsy_null", "status": "probed",
       "evidence_pointer": "behaviour-inventory.md#edge-input-checklist"},
      {"item_id": "empty_map_lookup", "status": "not_applicable",
       "reason": "no mapping lookup in the target"}
    ]
  },
  "mutations": [{"id": "M01", "result": "KILLED"}]
}
```

`boundary_probe_attestation`, `severity_anchor_version` and
`edge_input_checklist` are part of the frozen payload (inside
the freeze hash): editing any of them after freeze fails hash
verification. The checklist must carry the current version
(`edge-input-v1`) and every item exactly once, each `probed`
with a non-empty `evidence_pointer` or `not_applicable` with a
non-empty `reason`, and the two fields are mutually exclusive
(a `probed` item carrying a `reason`, or a `not_applicable`
item carrying an `evidence_pointer`, is refused); an
attestation with `entries_checked: 0` cannot coexist with any
`probed` item, and one with `entries_checked` above 0 cannot
coexist with every item `not_applicable` — checked entries must
probe at least one item. Candidates for a future
`edge-input-v2` (not part of v1): duplicate key, whitespace-only
input, nested wrong shape, oversized input. The harness checks the
declaration is complete and coherent, never that a probe was
honest — that is the reviewer's check against the probe rows.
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

Mutation ids are canonicalised for the diff: numeric spellings
(`M1`, `m-1`, `MUT_001`, `mutation 1`) become `M01` (zero-padded
to at least two digits; `M0` becomes `M00`, `M100` stays `M100`;
an implausibly long numeric part is refused rather than
parsed), a bare number with no `M`/`mut`/`mutation` prefix is
not a numeric-scheme id and is not merged (`1` and `01` stay
distinct), and other ids are
stripped, upper-cased and separator-normalised (`foo_bar` and
`FOO-BAR` both become `FOO-BAR`). The diff lists canonical ids
and a raw→canonical mapping for any id that was rewritten. Two
ids in one record that canonicalise to the same id are refused
at validation, never silently merged. Canonicalisation unifies
naming only: it does not prove two ids denote the same mutation
definition, and different mutation sets or definitions on the
two sides must still be disclosed as such — an id collision
across different sets is a naming accident, not evidence the
same mutation changed result.

Legacy baselines: a baseline missing any of
`boundary_probe_attestation`, `severity_anchor_version`, a
current `edge_input_checklist`, or a `severity_basis` on any
P0/P1 finding — including a partial-new baseline carrying only
some of them — is legacy. It is still
readable by `diff`; the report marks `baseline_legacy` with
`baseline_legacy_reasons` naming what is missing, and the
`protocol_current` check fails, so the diff result is FAIL even
when every tolerance check passes (the tolerance checks stay
visible separately: "tolerances pass, protocol legacy"). A
legacy baseline can never claim a pass under the new protocol
shape — it is comparison material until a new baseline is
frozen under the new shape. A baseline carrying an older
checklist version is legacy on that ground alone: its item
shape belongs to that version and is not validated against the
current item set (the diff reports
`edge_input_checklist:version` and `protocol_current` fails,
rather than erroring on the old shape); a baseline carrying the
current version with a malformed shape still errors. A rerun
record, by contrast, must carry the new fields to freeze at all.

## What the harness enforces / does not enforce

Enforces: freeze before diff, hash integrity after freeze
(attestation, anchor version and edge-input checklist inside
the hash), no re-freeze, operator distinct from seq2, baseline
operator matches the declared seq2 operator, tolerances
(baseline recall ≥ 80% gated; Jaccard/precision/raw counts
auxiliary), `protocol_current` (a legacy or partial-new
baseline cannot pass), classification completeness and shape
(judgement `anchor_ref` must equal the rerun anchor version),
current-anchor version on new records, severity-anchor version
equality when the baseline carries one, `severity_basis`
present on P0/P1 findings in new records, attestation coherence
(`entries_checked` vs `classes_probed`), edge-input checklist
completeness and coherence (current version on new records,
every item exactly once, probed needs evidence and no reason,
not_applicable needs reason and no evidence, no probed claim
when `entries_checked` is 0 and not all-not_applicable when it
is above 0; an older-version baseline checklist is legacy, not
a shape error), baseline-zero recall undefined and fail-closed,
classification counts disclosed, score within 0–100,
`started_at` ISO with timezone and not after `frozen_at`,
mutation ids canonicalised for the diff with intra-record
canonical collisions refused, mutation-set diff disclosed.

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
- [ ] NIN-927 edge-input checklist + recall-primary gate +
      mutation-id canonicalisation landed and reviewed.
- [ ] 陳皮 picks re-validation option A, B or C.
- [ ] If A: held-out target chosen, new baseline frozen under
      the new record shape, blind rerun, diff, classification,
      pack.
- Until a re-validation passes, A2 acceptance is **not met**
  and must not be claimed; the accepted FAIL is the result.

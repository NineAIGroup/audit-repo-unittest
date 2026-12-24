# A11 evidence completeness (NIN-885)

## Rule

A pack must contain the evidence behind its own headline
numbers. If a number on the summary page cannot be re-derived
from files inside the pack, the pack fails validation — it is a
claim, not evidence. Depends on A8-L1 (NIN-878): the anchor
receipt is a required category and must be at proof level L1.

## Required categories

Listed with sha256 in `json/evidence-manifest.json`
(schema `evidence-manifest/1.0`):

| Category | Contents |
|---|---|
| `baseline_logs` | baseline run logs + JSON results sidecar (integer `tests_total_defined/executed/passed/failed/skipped`) |
| `coverage` | coverage artifact: coverage.py JSON (`totals.percent_covered`, …) or `{coverage_pct, statements_total, statements_missed}` |
| `mutation_config` | JSON `{"mutants": [{"id": "M01"}, …]}` |
| `mutation_results` | one JSON per mutant: `{"id": …, "result": "KILLED\|SURVIVED\|INFRA_ERROR\|TIMEOUT"}` — config ids and result ids must match exactly |
| `probe_scripts` | probe scripts that were run |
| `probe_outputs` | their captured outputs |
| `manifests` | before/after file manifests |
| `decision_snapshot` | owner-decision snapshot (e.g. decisions.tsv) |
| `bundle` | must list `json/checkpoint-bundle.json` |
| `anchor_receipt` | must list `json/anchor-receipt.json`, proof level L1 |

Files under `evidence/` that no category lists fail validation
(unaccounted evidence). Listed files must exist and hash-match;
a tampered or stale manifest fails naming the file.

## Headline claims

Every headline number in `json/raw.json` — tests defined /
executed / passed / failed / skipped, mutations sampled / killed
/ survived, coverage pct, findings count — needs a
`headline_claims` entry `{claim, value, evidence: [relpath…]}`
pointing at listed evidence. The claim value must equal
`raw.json`, and the number must recompute from the packed
evidence (baseline sidecar, coverage artifact, per-mutant
results vs config, findings list). Any disagreement fails,
naming the number.

## External evidence

Only as a stable reference: `{"issue_id": "NIN-878",
"comment_id": "…", "purpose": "…"}`. Bare URLs and free-text
pointers fail — they rot and cannot be checked.

## How

```sh
# declaration: categories + headline_claims + external_evidence
python3 scripts/evidence_pack.py seal --pack PACK_DIR \
    --declare declaration.json
python3 scripts/evidence_pack.py validate --pack PACK_DIR
python3 scripts/evidence_pack.py recompute --pack PACK_DIR
```

`seal` only hashes what is declared; an incomplete pack still
fails `validate`, naming each missing category/file/number.
Deleting the experiment folder afterwards changes nothing:
validation and recompute read the pack alone.

## Limits

- Recompute checks arithmetic against the canonical sidecars,
  not that the sidecars faithfully transcribe the raw logs; the
  logs travel in the pack so a reviewer can spot-check, and the
  anchor receipt (L1) freezes both together.
- Coverage recompute trusts the artifact's totals (and checks
  internal consistency for the `{coverage_pct, statements…}`
  form); it does not re-run coverage.
- Findings count recomputes from `raw.json`; whether each
  finding is justified remains reviewer judgement.

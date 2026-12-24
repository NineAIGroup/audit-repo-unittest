[Contents](toc.md) · Previous: [Process and skills](process-and-skills.md) · Next: [Evidence and limits](evidence-and-limits.md)

# Report JSON schema

> [!IMPORTANT]
> Conclusion: TODO one-sentence conclusion for this section, with the headline numbers it rests on.

## Which file to consume

| Consumer | File | Why |
|---|---|---|
| DevOps / auditor decision | [audit-summary.json](../json/audit-summary.json) | Verdict, scores, categories, gate, actions in one place |
| ELK / Kibana / table dashboard | [audit-summary.json](../json/audit-summary.json) `dashboard` | One flat object, typed scalars, stable keys |
| Evidence drill-down | [raw.json](../json/raw.json) | Full metrics, per-mutation results, inventory, checkpoints, limits |
| Human reading | [Contents](toc.md) | Linked report pages |

## audit-summary.json fields

Schema version: `audit-summary/1.0`. TODO score model id and status (provisional index, not a gate basis).

| Field | Type | Required | Meaning |
|---|---|---|---|
| `schema_version` | string enum | yes | `audit-summary/1.0` |
| `snapshot` | object | yes | Repo, full commit, audit sequence, snapshot kind |
| `verdict` | object | yes | Labels, overall/suite scores, gate readiness |
| `score_derivation` | object | yes | Formula, thresholds, bands, cap rules, single-count ledger |
| `categories[]` | array | yes | Six categories: points, weight, pct, status, deductions |
| `dashboard` | flat object | yes | ELK/table-ready typed scalars only |
| `checks` | object | yes | passed / failed / not_checked rows with id and title |
| `findings[]` / `actions[]` | arrays | yes | Priority, severity, status, suggested owner, effort |
| `gate` | object | yes | Gate decision and operational checks table |
| `devops_sufficiency` | object | yes | Per-decision sufficiency and remaining gaps |
| `evidence_pointers` / `trend` | object | yes | Drill-down refs and diff rules |

## raw.json fields

Raw schema version `1.0`: full metrics, coverage modules, per-mutation results, findings with fixture fields, history, checkpoints, limits, evidence index, and an optional `revision` object when this deliverable revises an earlier report format. Coverage percent is tool-reported in raw schema 1.0.

Checkpoint claims: `checkpoints[]` entries may carry `content_result`, `formal_result`, and `deviation` beside the legacy `result` (which must equal `formal_result`). A formal PASS claim is only valid backed by `json/checkpoint-bundle.json`, revalidated against its evidence. Legacy checkpoints carrying only `result: PASS` are unverified historical records with no evidence bundle behind them; consumers must not treat a legacy result-only PASS as a formal gate PASS.

## Dashboard ingestion

The `dashboard` object contains scalar values only: numbers as numbers, booleans as booleans, enums as strings, no nulls, no nested objects or arrays. Ingest it as one document per audit, keyed by repo + snapshot_kind + audit_sequence.

## Versioning and compatibility

| Rule | Detail |
|---|---|
| Schema versions | Raw `1.0`; summary `audit-summary/1.0`; breaking changes bump the version |
| Unknown fields | Consumers must ignore unknown fields |
| Stable keys | Dashboard keys are stable within a schema version; new keys may be added |
| Score comparison | Score model id must match before scores are diffed or compared |
| Legacy | Single-file `report.json` deliverables remain readable; new reports use the split |

## Validator

TODO record the validate command run and its result for this deliverable.

---

[Contents](toc.md) · Previous: [Process and skills](process-and-skills.md) · Next: [Evidence and limits](evidence-and-limits.md)

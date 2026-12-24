# Unit test audit report — TODO project

| Field | Value |
|---|---|
| Project | TODO repo |
| Snapshot commit | TODO full 40-char hash |
| Audit | TODO audit id (sequence TODO, snapshot kind TODO), TODO date |
| Python / runtime | TODO used; TODO target |
| Verdict | TODO headline label (app-only: TODO) |
| Score | TODO / 100 provisional index; suite quality TODO / 100; gate readiness TODO READY/NOT_READY |
| Proof level | TODO L0 / L1 / L2 (L0 = no external anchor, internal consistency only; L1 = bundle hash anchored outside the pack, receipt in json/anchor-receipt.json; L2 = trusted timestamp + signatures, design only) |

> [!IMPORTANT]
> Conclusion: TODO verdict in one sentence, headline numbers, and the gate-readiness reason. The numeric score is a provisional index, not a gate basis; the verdict label is primary.

## Executive dashboard

| Metric | Result | Threshold | Status | Evidence |
|---|---:|---|---|---|
| Verdict (headline) | TODO | Pre-registered label rules | TODO | [Verdict and baseline](mds/verdict-and-baseline.md) |
| Overall score (provisional index) | TODO / 100 | Bands in score derivation | TODO | [Executive summary](mds/summaries.md) |
| Suite quality score | TODO / 100 | Excludes documentation/gate category | TODO | [Executive summary](mds/summaries.md) |
| Gate readiness | TODO | Cap rules | TODO | [Findings](mds/findings.md) |
| Tests passed | TODO / TODO | 0 failed, skips accounted | TODO | [Verdict and baseline](mds/verdict-and-baseline.md) |
| Mutations killed | TODO / TODO | Sampled set | TODO | [Mutation results](mds/mutations.md) |
| Coverage | TODO / TODO statements | Stated denominator | TODO | [Verdict and baseline](mds/verdict-and-baseline.md) |

## Start here

Full report, findings and reader guide: [Contents](mds/toc.md). Executive decision: [Executive summary](mds/summaries.md). Machine-readable decision record: [audit-summary.json](json/audit-summary.json). Full raw record: [raw.json](json/raw.json).

On any conflict between markdown and JSON, `audit-summary.json` wins for decision numbers and `raw.json` wins for raw evidence.

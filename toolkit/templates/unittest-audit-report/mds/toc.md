[Contents](toc.md) · Next: [Executive summary](summaries.md)

# Contents

| Field | Value |
|---|---|
| Project | TODO repo |
| Snapshot commit | TODO full 40-char hash |
| Audit | TODO audit id, sequence, snapshot kind, date |
| Verdict | TODO headline label (app-only: TODO) |
| Score | TODO / 100 provisional index; suite quality TODO / 100; gate readiness TODO |

> [!IMPORTANT]
> Conclusion: TODO one-sentence conclusion for this section, with the headline numbers it rests on.

## Executive dashboard

| Metric | Result | Threshold | Status | Evidence |
|---|---:|---|---|---|
| Verdict (headline) | TODO | Pre-registered label rules | TODO | [Verdict and baseline](verdict-and-baseline.md) |
| Overall score (provisional index) | TODO / 100 | Bands in score derivation | TODO | [Executive summary](summaries.md) |
| Suite quality score | TODO / 100 | Excludes documentation/gate category | TODO | [Executive summary](summaries.md) |
| Gate readiness | TODO READY/NOT_READY | Cap rules | TODO | [Findings](findings.md) |
| Tests passed | TODO / TODO | 0 failed, skips accounted | TODO | [Verdict and baseline](verdict-and-baseline.md) |
| Mutations killed | TODO / TODO | Sampled set | TODO | [Mutation results](mutations.md) |
| Coverage | TODO / TODO statements | Stated denominator | TODO | [Verdict and baseline](verdict-and-baseline.md) |

## Findings at a glance

| ID | Finding | Priority | Severity | Status | Suggested owner | Effort |
|---|---|---|---|---|---|---|
| TODO F1 | TODO | TODO P0/P1/P2 | TODO | TODO | TODO | TODO |

Detail: [Findings](findings.md). Actions: [Suggestions and actions](suggestions.md).

## Who reads what

| Reader | Start here | Then |
|---|---|---|
| Owner | [Executive summary](summaries.md) | [Owner decisions](owner-decisions.md), [Suggestions and actions](suggestions.md) |
| DevOps | [Executive summary](summaries.md) | [Findings](findings.md), [Report JSON schema](report-json-schema.md) |
| Auditor | [Verdict and baseline](verdict-and-baseline.md) | [Evidence and limits](evidence-and-limits.md), [History and trend](history-and-diff.md) |
| Dashboard builder | [Report JSON schema](report-json-schema.md) | [History and trend](history-and-diff.md) |

## Contents

| Section | Question it answers | Primary reader |
|---|---|---|
| [Contents](toc.md) | What is the result and where do I read next? | All readers |
| [Executive summary](summaries.md) | What is the executive decision? | Owner, DevOps, auditor |
| [Verdict and baseline](verdict-and-baseline.md) | How were verdict and score derived? | Auditor, tech lead |
| [Test quality](test-quality.md) | Are the tests well built? | Test engineer, tech lead |
| [Mutation results](mutations.md) | Do sampled behaviour breaks get caught? | Test engineer, auditor |
| [Findings](findings.md) | What is wrong, how severe, who should fix it? | DevOps, repo owner |
| [Owner decisions](owner-decisions.md) | What must the owner decide? | Owner |
| [Suggestions and actions](suggestions.md) | What actions, in what order? | DevOps, repo owner |
| [History and trend](history-and-diff.md) | How does the next audit compare? | Auditor, dashboard builder |
| [Inventory summary](inventory-summary.md) | What was counted and how? | Auditor, test engineer |
| [Process and skills](process-and-skills.md) | How was the audit run? | Auditor, tech lead |
| [Report JSON schema](report-json-schema.md) | Which JSON do I consume and how? | DevOps, dashboard builder |
| [Evidence and limits](evidence-and-limits.md) | What evidence exists and what was not checked? | Auditor |

## Report files

| File | Purpose | Stability |
|---|---|---|
| [README](../README.md) | Entry page mirroring this dashboard | Stable entry point |
| [audit-summary.json](../json/audit-summary.json) | Auditor decision file; flat dashboard record | Schema `audit-summary/1.0`; stable keys |
| [raw.json](../json/raw.json) | Full raw machine record (evidence, mutations, inventory) | Raw schema 1.0 |

On any conflict between markdown and JSON, `audit-summary.json` wins for decision numbers and `raw.json` wins for raw evidence.

---

[Contents](toc.md) · Next: [Executive summary](summaries.md)

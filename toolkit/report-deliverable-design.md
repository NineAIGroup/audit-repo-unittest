# Report deliverable design: md for humans, json for machines

Date: 2026-12-21. Status: design for the unittest-audit-report structure. Companion files: templates/unittest-audit-report/mds/ skeletons, templates/report-skeleton.json, templates/report.schema.json, templates/examples/report.json, scripts/report_pack.py.

## Why two halves

One audit produces two reading needs. Humans need result, what, and why in prose they can skim in a minute. Machines need the same facts as numbers, enums, and id-linked arrays for indexing, dashboards, trend lines, and alerts. Writing both halves by hand invites drift. This design keeps one numeric source of truth, json/report.json, and lets the md files repeat numbers for reading comfort. On any conflict, json wins. Both toc.md and summaries.md carry that rule so either file stands alone when forwarded.

## Who, why, what

Stakeholders first. Fields follow stakeholder questions, never the reverse.

| Stakeholder | Why they open the report | What they must answer in under a minute |
|---|---|---|
| Project owner | Trust the suite, pick first fixes | Verdict in one line. Indicative score with basis. Top gaps. First action. |
| Tech lead, reviewer | Merge and release confidence | Baseline pass and skip picture. Coverage. Core kill evidence. Evidence pointers. |
| Test engineer | Write the missing tests | Per finding behaviour, risk, fixture needed, prototype test name, effect if broken. |
| DevOps, CI owner | Trend tracking and gates | Time series per audit run: verdict, pass rates, coverage, kill rate, snapshot identity. |
| Machine consumer | Programmatic analysis and indexing | Stable enums. Named formulas. Id-linked arrays. Ordering keys. Null policy. |
| Auditor, future agent | Reproduce or re-audit | Method, thresholds, mutation list, sandbox boundaries, checkpoint verdicts, evidence bases. |

Questions with no field were dropped in design review. Fields with no stakeholder question were dropped too. The schema doc in each delivered report repeats this mapping field by field.

## Analysis flow becomes data flow

Json object order follows audit process order, so a reader walks the same path the auditor walked:

1. Identity. schema_version, generated_at, repo commit, audit_sequence, snapshot_kind. Which snapshot, when, in what trend order.
2. Baseline metrics. Defined versus executed tests, passed, failed, skipped, assertions with provenance, durations, flake count.
3. Coverage. Tool totals plus per-module statements, missed lines expanded as integers.
4. Test quality. Strengths and weaknesses as review judgement, separate from counts.
5. Mutation funnel. Sampled, killed, survived, infra errors, timeouts, then per-mutation result, failing tests, mechanism, prototype proof flags. This funnel is the core trust signal: test counts say tests exist, the funnel says whether breaks die.
6. Findings. F1 onward, each with fixture_needed, evidence refs, dual status fields for scope readings.
7. Owner decisions. Items that must not lock into tests yet, kept machine-readable so no consumer mistakes them for testable gaps.
8. Suggestions. Priority groups linked back to finding and decision ids.
9. History. One row per audit run with identical metric keys and structured snapshot identity, so dashboards chart trends without joining unlike snapshots by mistake.
10. Process provenance. Skills used, OpenSpec use, checkpoints, marker protocol, same-vendor reviewer caveat.
11. Inventory summary. Scope size with counting method stated beside the numbers.
12. Limits and evidence index. What was not run, and where every artefact lives under named bases.

## Json structure decisions

- Keys are snake_case. Counts are integers. Percents carry one decimal in the written file.
- Verdict labels use exactly five names: No tests, Decorative, Weak, Useful with important gaps, Strong.
- Mutation results use KILLED, SURVIVED, INFRA_ERROR, TIMEOUT with underscore spellings pinned in json, even where playbook prose uses hyphens.
- Two prototype_status vocabularies exist on purpose. Mutations carry PROVEN_RED_GREEN, NOT_APPLICABLE_KILLED, or ABSENT. Suggestions carry PROVEN, GREEN_ONLY, or NONE. Never mix the two sets.
- Commit hashes are full 40 character strings. Short hashes fail validation.
- Grouping key for dashboards is repo name plus snapshot_kind plus audit_sequence. Never commit alone: an expanded test suite can sit uncommitted on the same app commit, and grouping by commit would collapse two unlike snapshots into one point.
- Null policy has three distinct meanings. Zero means measured zero. Null means unknown, not measured, or not assigned, paired with a basis or state field. Empty array means measured none. Fields that may legitimately stay null in a completed report are enumerated in the schema doc, including app-only numeric score, null prototype objects on killed mutants, the findings row with no prototype, history app-only verdict on the first audit, and checkpoint session fields while a gate pends.
- Score fields are indicative translations, never official measurements. Each score carries its own basis text and an unofficial flag. A score from one snapshot never copies into another snapshot row or into the current verdict.
- History rows carry snapshot_kind: ORIGINAL, REAUDIT_ORIGINAL, or ENHANCED_UNCOMMITTED_WORKTREE, with app commit and tests commit as separate fields, the tests commit null for the uncommitted expanded run with the reason in note. Dual verdict fields per row keep headline and app-only readings apart.
- Evidence paths use named bases: REPO, AUDIT1_EXP, AUDIT2_EXP, AUDIT3_EXP, DELIVERABLE. Paths are relative to the named base. Absolute local paths are banned in json and pack validation greps for them.
- Reviewer session ids follow the upstream eval precedent: sha256 plus first 12 hex chars of the sha256 of the raw id, or null while a gate pends. Raw session ids fail validation when anchored at field start.

## Formulas, stated once

- pass_rate_pct equals passed divided by executed, times 100. Denominator excludes skipped tests, because skipped tests did not run.
- pass_rate_of_defined_pct equals passed divided by defined, times 100. Denominator includes skipped tests. Both fields ship, named in full, because gates differ on which denominator matters.
- kill_rate_pct equals killed divided by killed plus survived, times 100. Infra errors and timeouts stay out of the denominator, because they carry no evidence about tests.
- kill_rate_of_sampled_pct equals killed divided by total sampled, times 100.
- Validator recomputes all four formulas on the top level and on every history row, tolerance 0.06 absolute for one-decimal rounding.
- coverage_pct is tool-reported and is not formula-checked in schema version 1.0. Tool reporters print rounded module percents whose totals drift from recomputation by up to about half a point. The validator checks integer sums instead: module statements sum to the total, module missed sum to the missed total. A future recompute rule needs tolerance at least 0.5, recorded here so nobody adds a tight check later by accident.

## Md structure decisions

Human reading order mirrors the json flow and the audit flow:

1. toc.md. File map, who reads what, json-wins rule, one paragraph result.
2. summaries.md. The one minute owner page: verdict, score with basis pointer, numbers table, top gaps, first actions. Carries the json-wins rule standalone.
3. verdict-and-baseline.md. Thresholds, baseline runs, skip accounting, coverage picture.
4. test-quality.md. Strengths and weaknesses with file pointers, qualified test check.
5. mutations.md. Every sampled break, kill mechanisms read per mutant, prototype proof standard.
6. findings.md. One subsection per finding: behaviour, evidence, effect if broken, fixture needed, prototype.
7. owner-decisions.md. Decision owed items with test locking status.
8. suggestions.md. Priority groups with test names and prototype honesty per item, plus the do-not-test list.
9. history-and-diff.md. Trend table by snapshot kind, mechanical diff classification for replay audits.
10. inventory-summary.md. Counting method first, then totals by area, discrepancies flagged instead of smoothed over.
11. process-and-skills.md. Boundaries, skill use per skill, OpenSpec use, checkpoints, marker protocol pointer.
12. report-json-schema.md. Field by field documentation, each field mapped to its stakeholder question.
13. evidence-and-limits.md. Limits, not-run list, evidence index by base.

Section files stay short. Detail lives in findings and mutations. Summaries repeats numbers for standalone forwarding and says json wins.

## Worked example provenance

templates/examples/report.json is a worked example taken from a real Python audit deliverable (the audit3 run on atcp-poc_python311 at commit 7d9af7485f90ae54af82f201cd953a38630a204a). Five checkpoint session values were redacted to sha256 short hashes for commitment. Numeric values and generated_at are unchanged from the source deliverable. The source experiment folder is not part of this repository; evidence paths inside the example use named bases for that reason. Filled md files from that run stay outside this repository by scope control; this repository ships skeletons plus the example json.

## Packager

scripts/report_pack.py is stdlib only. It scaffolds the mds skeleton plus report skeleton, validates a completed report against the named subset of the schema (required keys, enums, formulas, hash shape, path bans, session format, fixture fields), and packs an md dir plus a json file into the unittest-audit-report structure after validation. The JSON Schema file is the external contract for dashboard builders. The validator enforces a named subset and the key-diff bridge between schema, skeleton, and example is checked before every toolkit release that touches these files. Skeleton output fails validation by design until filled; scaffold stdout says so.

## Limits

- The example comes from one Python and Flask audit at one commit. Field shapes generalise, values do not.
- Indicative scores remain judgement translations. Dashboards should chart verdict labels and measured rates first, scores second.
- Cross-vendor judging, filled md examples for other stacks, and automatic md generation from logs stay out of scope for version 1.0. The packager validates and packs; it does not write findings prose.

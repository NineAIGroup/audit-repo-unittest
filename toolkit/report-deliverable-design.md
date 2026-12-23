# Report deliverable design: md for humans, json for machines

Date: 2026-12-21; v2 split design 2026-12-23. Status: v2 is the default structure; the v1 single-file design below is retained as history and for backward compatibility. Companion files: templates/unittest-audit-report/ (README + mds/ skeletons), templates/report-skeleton.json, templates/audit-summary-skeleton.json, templates/report.schema.json (raw), templates/audit-summary.schema.json, templates/examples/ (report.json legacy, raw.json + audit-summary.json split), scripts/report_pack.py.

## Why two halves

One audit produces two reading needs. Humans need result, what, and why in prose they can skim in a minute. Machines need the same facts as numbers, enums, and id-linked arrays for indexing, dashboards, trend lines, and alerts. Writing both halves by hand invites drift. V2 (the default) keeps two machine records with distinct jobs: json/raw.json is the full raw evidence record and json/audit-summary.json is the auditor decision record; audit-summary.json wins for decision numbers, raw.json wins for raw evidence, and the md files repeat numbers for reading comfort. README.md, toc.md and summaries.md carry that rule so any of them stands alone when forwarded. (V1 kept a single json/report.json; legacy deliverables still validate, see Backward compatibility.)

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

scripts/report_pack.py is stdlib only. It scaffolds the split structure (README.md entry page, 13 md skeletons, json/raw.json and json/audit-summary.json skeletons), validates a completed report directory or json file against the named subset of the schemas (required keys, enums, formulas, category arithmetic, gate cap, dashboard core keys and flatness, raw/summary cross-checks, linkable toc, link/anchor resolution, hash shape, path bans, session format, fixture fields; malformed types, huge or non-finite numbers produce errors, never crashes), and packs an md dir plus raw json (plus --summary and the required --readme for split) into the unittest-audit-report structure. Pack stages the output and only moves it into place after the staged folder passes directory validation, so pack never produces an invalid deliverable; a failed pack leaves the output untouched. The JSON Schema file is the external contract for dashboard builders. The validator enforces a named subset and the key-diff bridge between schema, skeleton, and example is checked before every toolkit release that touches these files. Skeleton output fails validation by design until filled; scaffold stdout says so.

## Limits

- The example comes from one Python and Flask audit at one commit. Field shapes generalise, values do not.
- Indicative scores remain judgement translations. Dashboards should chart verdict labels and measured rates first, scores second.
- Cross-vendor judging, filled md examples for other stacks, and automatic md generation from logs stay out of scope for version 1.0. The packager validates and packs; it does not write findings prose.

## V2 split design (2026-12-23, default)

A DevOps/auditor review of a real deliverable found the v1 report
enough to judge suite quality but not enough to decide CI/merge/
release gates: no operational gate table, no flat machine record for
dashboards, plain-text contents, and one json file mixing raw
evidence with decision numbers. V2 splits the machine half and
professionalises the human half:

    unittest-audit-report/
        README.md                 entry page: title block, dashboard, start-here links
        mds/                      13 section files, nav lines, linkable toc
        json/raw.json             full raw record (schema 1.0, as v1 report.json)
        json/audit-summary.json   auditor decision record (audit-summary/1.0)

On conflict, audit-summary.json wins for decision numbers and
raw.json wins for raw evidence; toc.md, summaries.md and README.md
carry that sentence. Raw keeps every v1 field plus an optional
top-level `revision` object recording a report-format revision of an
earlier deliverable (the original split deliverable used the legacy
alias `nin851_revision`, which the validator still accepts; other
extra top-level keys still fail).

### Scoring model (provisional, capped, single-count)

The summary scores six categories — baseline_stability,
mutation_guarding, coverage, test_quality,
documentation_gate_honesty, maintainability_warnings — each with
weight, points, recomputed pct, and status (pass >= 80, warn >= 50,
fail < 50). Weights sum to 100; points sum to
verdict.overall_score_100. Suite quality recomputes over all
categories except documentation_gate_honesty, so a documentation/gate
failure does not masquerade as a weak suite. The score is a
provisional retrospective index, never a gate basis and never a
relabeling: the pre-registered verdict label stays primary, and
score_derivation records formula, bands, cap rules, and a
single-count ledger (each deduction counted in exactly one category,
so correlated evidence is not double-penalised). Cap rule: any P0
finding, or documentation_gate_honesty status fail, forces
gate_readiness_status not_ready and dashboard.gate_ready false,
whatever the score. The cap cannot be dodged by omission: when raw
is present, summary findings and dashboard findings_p0/p1/p2 counts
must match the raw findings, and a raw P0 caps the gate even if the
summary lists no findings.

### DevOps sufficiency and the gate table

devops_sufficiency answers per decision (trust the suite, merge,
release, trend) whether the report is enough and what is missing.
gate.checks is an operational table — id, check, threshold,
frequency, failure_action, plus command/owner/override where known —
so DevOps can wire CI from the report without re-deriving policy.
checks.passed / failed / not_checked list structured rows with id
and title; not_checked is explicit, never silently empty by omission.

### Dashboard / ELK record

audit-summary.json `dashboard` is one flat object of typed scalars
(str/int/float/bool; no null, no nested object or array), ingestible
as one ELK/table document per audit keyed by repo + snapshot_kind +
audit_sequence. Dashboard overall/suite/gate values and per-category
score_<id>_pct fields must match verdict and categories; the
validator recomputes them. Consumers must ignore unknown fields;
dashboard keys are stable within audit-summary/1.0 and new keys may
be added. A core key set is required in every dashboard (gate_ready,
overall/suite scores, gate_readiness_status, verdict, tests
passed/skipped, coverage_pct, mutations killed/sampled, findings
p0/p1/p2, categories pass/warn/fail, repo, commit, audit_sequence,
snapshot_kind, schema_version), mirrored as `required` in
templates/audit-summary.schema.json; gate_ready is true exactly when
gate_readiness_status is ready. Null-versus-zero stays in raw/summary prose fields; the
dashboard omits or zeroes only measured values, never invents them.

### Md professional format

Every section file carries a Contents/Previous/Next nav line top and
bottom, an H1, a conclusion alert placeholder, and key-number or
dashboard tables; toc.md is a linkable contents table plus reader
guide (plain-text .md entries fail validation), findings.md carries
a register plus a verify section, summaries.md carries the gate
table, and report-json-schema.md documents raw versus summary,
dashboard ingestion, and unknown-fields-ignore. No decorative emoji.
Relative links and GitHub anchors must resolve inside the report
root, including ../README.md and ../json/*.json. The link checker
covers inline links, reference-style links ([text][id] and [id][]
with definitions) and HTML href/src, and ignores fenced code blocks
(``` or ~~~); shortcut reference links ([id] alone) are not checked,
being indistinguishable from bracketed prose.

### Backward compatibility

Legacy deliverables (mds/ + json/report.json) still validate, both as
a directory and as a json file, and pack without --summary produces
the legacy structure. `validate PATH` detects split versus legacy
from json/; file mode accepts --summary and --md-dir for split
cross-checks. A folder holding both split json and a stale legacy
report.json fails until the stale file is removed; a forced re-pack
removes stale md/json files. The legacy worked example
templates/examples/report.json is unchanged.

### V2 worked example provenance

templates/examples/raw.json and templates/examples/audit-summary.json
are copied from the reworked NIN-849 audit deliverable (atcp report,
verdict Useful with important gaps, overall 80/100, suite quality
85.6, gate not_ready), with nin851_revision renamed to the generic
revision object. The pair passes validate_summary plus raw/summary
cross-checks, and the original deliverable folder passes directory
validation unchanged. The audit-summary skeleton is
structure-complete with TODO/zero values and fails validation until
filled, like the raw skeleton.

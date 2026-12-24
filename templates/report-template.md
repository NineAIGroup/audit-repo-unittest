# <project> unit test audit report

Date: <date>. Target: <repo copy at commit>. Method: AGENT.md playbook with embedded pstack skills. Playbook: AGENT.md.

Pointer: full audits write the split unittest-audit-report structure (README.md + mds/ + json/raw.json + json/audit-summary.json) instead of this single file. See report-deliverable-design.md at the repo root and scaffold with scripts/report_pack.py. This template remains for short single-file reports; legacy json/report.json deliverables still validate.
Delivery format: <language, point form or prose, simple wording or full, indicative score on request or not>.
Proof level: <L0 / L1 / L2>. L0 = no external anchor, this report only proves internal consistency. L1 = bundle hash anchored outside the pack (receipt: json/anchor-receipt.json). L2 = trusted timestamp + author/reviewer signatures (design only, not yet implemented).

Delivery checklist, all six required before handback: verdict first, key numbers, top gaps, top suggestions, limits, confirmation the original repo stayed unmodified.

## Verdict

<One of exactly: No tests / Decorative / Weak / Useful with important gaps / Strong.>
<Justify with numbers: test count defined and executed, baseline result, mutations killed and survived with denominators, any whole area with zero tests. State the counting rule for areas that sit outside app scope, and give the app-only reading beside the headline label when scope exclusions apply.>

Indicative score, only when the owner asked for one: <value out of 10 or null> per reading, each with its own basis sentence, and the words not an official audit measurement. Never copy a score from a different snapshot.

## Boundaries and isolation

- Original repo modified: <no, with hash manifest evidence / yes, explain>.
- Location map: project read only, sandbox runs, vendor clones, global installs zero or listed.
- Where runs happened: <sandbox path>. What stayed untouched: <services, accounts, state>.
- Isolation established how: <temp home, fakes, env cleared, bytecode protections on>. Blockers: <none / describe>.
- Coverage: <number and tool / unavailable, not installed just for a percentage>.

## Baseline

Pass rate formulas, named in full because dashboards trip on this: pass_rate_pct divides passed by executed. Pass_rate_of_defined_pct divides passed by defined. State both values.

| Run | Result |
|---|---|
| <test command> run 1 | <passed / failed / skipped, duration> |
| <test command> run 2 | <> |
| <test command> run 3 | <> |
| typecheck / lint / build | <exit codes> |
| fresh-clone probe, build output removed | <result, every skip accounted with reason> |

## Behaviour inventory

Counting method, stated before numbers: <for example data rows in the filled inventory table, with_no_test counts rows whose evidence cell contains the text none found. Note the narrowness of the substring rule.> Totals: <behaviours total, with no test, per area>. Full filled table lives in the separate inventory file referenced in the evidence index.

## Test quality, direct inspection

Good, do not break: <mock boundaries, assertion strength, fixtures, with file and line>.
Weak: <levels mixed, speed, one test many behaviours, weak assertions, isolation tails, fixed sleeps, fake fidelity risk>. File and line each.
Qualified check: <for each key test area, would breaking the behaviour fail the test, and would a pure internal refactor keep it green. Cite mutation evidence for the first half.>

## Mutation results

| ID | Break applied | Result | Caught by | Mechanism |
|---|---|---|---|---|
| M01 | <> | KILLED / SURVIVED / INFRA-ERROR / TIMEOUT | <test name / none> | <precise single test / broad suite failure / survived> |

Kill means a test failed for the right reason. Read every kill log and state the mechanism. A byte-exact formatting accident counts as a kill with a weak mechanism, and the report says so.

## Verified findings

Main list only: survived mutations, documented behaviour with no test, silent skips, zero-coverage areas proven by search.

### F1. <behaviour>

Behaviour: <intended behaviour and source, documented over asserted over inferred>.
Evidence: <mutation id and run output, or file and line, or search result>.
If it breaks: <failure that escapes, in user terms>.
Fixture needed: <what the suggested test needs beyond existing fixtures, or none>.
Prototype: <test name, red against mutant, green on original / none>.

## Owner decisions

Items that carry no run proof and need an owner ruling before any test locks them in. One row per item: topic, linked findings, decision needed, test locking status DO_NOT_LOCK_YET.

## Suggestions

### P0

1. <Concrete test name and case. Why first. Prototype status proven, green-only, or none.>

### P1

1. <>

### P2

1. <>

### What not to test

- <Snapshot everything, coverage chasing, mocking the subject, locking wording, real external integration in the suite. Adapt to this repo.>

## Candidate mutations considered

Rows the agent considered and kept out of the headline sample, each with the reason: comparability, low damage, unobservable, unreachable, prose only, or open owner contract. State the comparability cost of repeating an earlier sample verbatim.

## History and diff

Only for replay audits. Table with one row per audit: date, snapshot kind (original, re-audit original, or expanded uncommitted worktree), commit, verdict overall, verdict app-only, tests defined and executed, coverage, mutations killed and survived. Classify every diff against the previous report as numbers changed, wording only, process only, or scope decision changed. Numbers changed means investigate first. Never join rows across snapshot kinds as if code changed.

## Skills and process

- Boundaries: <sandbox recipe and manifest evidence summary.>
- Scope exclusions: <areas the owner excluded, reason, and where the decision is logged. Verdict readings: headline counting rule here, app-only reading in the verdict section.>
- Skills used: <per skill, applied part and skipped part with reason. Embedded skills win over the appendix summary on conflict.>
- Agent markers: <pointer to checkpoint verdicts and decision rows that carry marker audit results. The marker protocol itself lives in AGENT.md, not here.>
- Checkpoints: <CP-A to CP-D results with reviewer session ids, or state no checkpoint ran and why.>

## Method retrospective

What worked: <>. What was subjective: <>. What to change before reusing on an unknown repo: <>.

## Limits

- Languages and frameworks actually tried: <>.
- Mutations: <count, scope of tests run per mutation, headline set identity versus earlier audits>.
- Not run: <real external, real service, reboot> and why.
- Baseline runs: <count>. No flake observed is not proof of no flake.
- A survived mutation proves absence of a guard. It never proves current behaviour broken.

## Evidence index

- decisions.tsv
- <manifest before and after, with exclusion list>
- <baseline logs>
- <mutation summary and logs>
- <prototype tests and red/green logs>
- <filled behaviour inventory file>

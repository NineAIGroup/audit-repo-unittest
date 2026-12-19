# <project> unit test audit report

Date: <date>. Target: <repo copy>. Method: pstack (interrogate, tdd,
show-me-your-work, unslop) plus OpenSpec lifecycle. Playbook: AGENT.md in
the unit test audit toolkit.

## Verdict

<One of: No tests / Decorative / Weak / Useful with important gaps / Strong.>
<Justify with numbers: test count, baseline result, mutations killed and
survived, any whole surface with zero tests.>

## Boundaries and isolation

- Original repo modified: <no, with hash manifest evidence / yes, explain>.
- Where runs happened: <sandbox path>. What was not touched: <services,
  accounts, state>.
- Isolation established how: <temp home, fakes, env cleared>. Blockers:
  <none / describe>.
- Coverage: <number and tool / unavailable, not installed just for a
  percentage>.

## Baseline

| Run | Result |
|---|---|
| <test command> run 1 | <passed / failed / skipped, duration> |
| <test command> run 2 | <> |
| <test command> run 3 | <> |
| typecheck / lint / build | <exit codes> |
| fresh-clone probe, build output removed | <result, skips accounted> |

## Behaviour inventory

<Copy the table from behaviour-inventory.md, filled in.>

## Verified findings

Main list only: survived mutations, documented behaviour with no test,
silent skips, zero-coverage surfaces proven by search.

### F1. <behaviour>

Behaviour: <intended behaviour and source>.
Evidence: <mutation id and green output, or file and line>.
If it breaks: <the failure that escapes, in user terms>.
Prototype: <test name, red against mutant, green on original / none>.

## Mutation results

| ID | Break applied | Result | Caught by |
|---|---|---|---|
| M01 | <> | KILLED / SURVIVED | <test name / none> |

## Test quality, direct inspection

Good, do not break: <mock boundaries, assertion strength, fixtures>.
Weak: <levels mixed, speed, one test many behaviours, weak assertions,
isolation tails, fixed sleeps, fake fidelity risk>. File and line each.

## Suggestions

### P0

1. <Concrete test name and case. Why first. Prototype status.>

### P1

1. <>

### P2

1. <>

### What not to test

- <Snapshot everything, coverage chasing, mocking the subject, locking
  wording, real external integration in the suite. Adapt to this repo.>

## Low-confidence opinions

<No evidence yet. Ambiguous behaviour needing an owner decision.>

## Method retrospective

What worked: <>. What was subjective: <>. What to change before reusing on
an unknown repo: <>.

## Limits

- Languages and frameworks actually tried: <>.
- Mutations: <count, scope of tests run per mutation>.
- Not run: <real external, real service, reboot> and why.
- Baseline runs: <count>. No flake observed is not proof of no flake.

## Evidence index

- decisions.tsv
- <manifest before and after>
- <baseline logs>
- <mutation summary and logs>
- <prototype tests and red/green logs>

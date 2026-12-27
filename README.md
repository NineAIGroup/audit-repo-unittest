# Unit test audit toolkit

A method for auditing the quality and coverage of an existing
test suite, then giving evidence-based suggestions for how tests should be
written or improved. Hand this folder to an agent with an unknown repo. The
agent needs no prior knowledge of pstack, OpenSpec, or the project this
toolkit was distilled from.

## Start here

1. Read `AGENT.md`. It is the full playbook. Follow it end to end.
2. Read `INSTALL.md` only if you want the underlying skills installed.
   Skills are embedded in skills/ (see skills/SOURCES.md there) and need no installation. `AGENT.md` contains a no-install fallback with
   the essential rules inline, so the method works without installing skills. You still need a shell, the project's own test toolchain, and Python 3.8+ if you use the mutation runner script (a manual mutation method is in AGENT.md if you have no Python).
3. Copy `templates/` into your experiment folder and fill them in as you go.
4. Read the synthetic worked examples in `templates/examples/`
   (`raw.json` + `audit-summary.json` for the split format,
   `report.json` for legacy): what filled evidence looks like and how
   the verdict numbers tie together. They use placeholder project
   identifiers (`example-org/example-service`) and are not a real
   project audit.

## What pstack is

pstack is a set of agent workflow skills and principles by Lauren Tan
("poteto"), published at https://github.com/backnotprop/pstack (MIT). It is
not a test framework. The principles this toolkit uses:

- Verify against evidence, not feel. A step is done when its check passes.
- Attack the premise before the details. The first assumption is often wrong.
- A finding survives only when a run proves it.
- Write plainly. Lead with the result. Cut filler.
- Prefer no test over a bad test.

Nine embedded pstack files carry this method: four skills plus five principle skills. See skills/SOURCES.md for the pinned commit, licence, and per-file adaptations. `interrogate` is adversarial review:
try to break the thing and prove each finding with a run. `tdd` defines a
good regression test: encodes intended behaviour, fails before, passes
after, narrowest executable check. `show-me-your-work` keeps one append-only
decision and evidence log. `unslop` is the writing standard for the report.

## What OpenSpec contributes

OpenSpec (https://github.com/Fission-AI/OpenSpec) is a spec-driven change
lifecycle: Explore, Propose, Apply, Review/Verify, Fix, Archive, Follow up.
This toolkit borrows the lifecycle as method. You do not need the OpenSpec
CLI to audit tests, and you must not run `openspec init` inside a repo you
are only auditing. Use the CLI only when the project already uses OpenSpec
or the user asks for it.

## The method in one paragraph

Do not assume there are no tests, and do not trust that green tests guard
anything. Inventory the behaviours that matter, ranked by risk and by how
well each behaviour is specified. Run the suite in an isolated copy to get a
baseline. Then interrogate: deliberately break one high-risk behaviour at a
time in the copy, run the tests, and record whether a test failed for the
right reason (killed) or the suite stayed green (survived). A survived
mutation is a verified gap, not an opinion. Write the verdict first, keep
verified findings separate from subjective suggestions, and prove each
suggested test with a prototype that fails against the mutant and passes
against the original code.

## Supported adapters and discover

Run discover first; it declares what can actually be measured
for a repo and reports unsupported dimensions as `not_checked`
with a reason instead of estimating:

    scripts/auditctl.py discover --repo path/to/repo

Supported adapters:

- **pytest/unittest + coverage.py** (Python): inventory,
  baseline, coverage and config-declared mutation for
  pytest-style and unittest suites (`scripts/audit_pytest_adapter.py`,
  sample config in `evals/sample/audit.yaml`).
- **Generic** (any stack): declare setup/test/list_tests/
  coverage commands in `audit.yaml` and the generic adapter
  records exit-code pass/fail plus counts only when a declared
  parser (JUnit XML, TAP, JSON lines, regex) can read them;
  otherwise counts are `null` at `low` confidence
  (`scripts/audit_adapter.py`, sample in
  `evals/script-harness/`). The generic adapter does not
  mutate.

Anything else is `not_checked` until an `audit.yaml` declares
its commands. Discover executes no repo code.

## Known limits

State these in every report. Do not claim generality the evidence lacks.

- First trialled on one TypeScript/Node project with Vitest, 18 tests,
  12 mutations. Since then also run on Python 3.11 with pytest and Flask
  (13 mutations, embedded-skill audit). Other languages and frameworks
  stay untested by this toolkit unless a run record says otherwise.
- Bytecode lesson from the Python run: a shared pycache prefix plus an
  equal-size swap mutant produced a false verdict from stale bytecode.
  The runner now defaults bytecode protections on. See AGENT.md.
- Mutation selection is judgement. A killed mutation proves that one break
  is caught. It does not prove the behaviour is fully guarded.
- The verdict scale has judgement at the boundaries. Report the numbers
  behind the verdict so a reader can disagree.
- Where no spec exists, intended behaviour is inferred. A survived mutation
  then proves "no test guards this", not "this behaviour is correct".
- Coverage percentage is supporting evidence only. Never install coverage
  tooling just to get a number, and never let a high percentage override a
  survived mutation.

## Report deliverable format

Full audits land as a split folder (v2, default):

    unittest-audit-report/
        README.md                 entry page: dashboard + start-here links
        mds/                      human reading path, 13 section files, linkable toc
        json/raw.json             full raw record (schema 1.0)
        json/audit-summary.json   auditor decision record (audit-summary/1.0)
                                  with a flat typed dashboard for ELK/tables

On conflict, audit-summary.json wins for decision numbers and
raw.json wins for raw evidence. Scaffold, fill, then validate the
whole folder before the deliverable checkpoint:

    scripts/auditctl.py gate init audit-work/checkpoint-bundle.json \
        --author-session sha256:<12 hex>
    scripts/auditctl.py pack scaffold --out unittest-audit-report
    scripts/auditctl.py pack validate unittest-audit-report
    scripts/auditctl.py pack pack --md-dir mds --json raw.json \
        --summary audit-summary.json --readme README.md --out unittest-audit-report

Checkpoint gates CP-A..CP-D are enforced with
scripts/auditctl.py gate (wrapping checkpoint_gate.py; direct
script invocation warns that it bypasses auditctl preflight): a hash-chained evidence bundle records
phase stamps, independent reviewer sessions, required checklist
items, and evidence hashes; advancing to the next phase is refused
until the preceding gate computes to formal PASS, and report
validation refuses a formal PASS claim without a valid bundle.
Retrospective review stays content-honest and formal FAIL. A
legacy result-only PASS is an unverified historical record, not
a formal gate PASS. Each new bundle pins the creating tool's
identity (name, version, git commit, source-tree sha256,
adapter, schema version) inside its ledger digest; validate
prints validator and bundle identities, refuses a major
version mismatch, and warns clearly on a legacy bundle with no
identity. See AGENT.md, Checkpoint gates.

Legacy single-file deliverables (mds/ + json/report.json) still
validate and pack: omit --summary/--readme when packing, or validate
the json file directly with optional --md-dir. Design rationale,
scoring model, gate table, dashboard rules, and worked example
provenance live in report-deliverable-design.md. JSON Schema
contracts: templates/report.schema.json (raw) and
templates/audit-summary.schema.json. Skeletons:
templates/report-skeleton.json and
templates/audit-summary-skeleton.json. Synthetic worked examples
(placeholder identifiers, not a real project):
templates/examples/raw.json + audit-summary.json (split) and
templates/examples/report.json (legacy). Short reports may still use
the single-file templates/report-template.md.

## Proof status

Not yet "proven" by the project's own definition (A1 controls
separate, A2 blind rerun in tolerance, A3 two non-pytest suites
config-only, A6 negative tests green, every delivery A8-L1
anchored, last 5 runs zero silent deviation). Point-in-time
check with evidence links: docs/proven-definition-check.en.md
(中文：docs/proven-definition-check.zh.md). Accurate description
until every row is met: POC proven useful on one Python/pytest
repo; reliability and generality under test.

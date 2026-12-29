# pytest/unittest adapter + coverage.py adapter (A5b, NIN-883)

Stacked after A5a (NIN-882): the Python flow runs on the same
`audit.yaml` contract, so an atcp-poc-shaped repo needs config
only. Sample: `evals/sample/audit.yaml`.

```bash
scripts/auditctl.py pytest-adapter list     --config evals/sample/audit.yaml
scripts/auditctl.py pytest-adapter baseline --config evals/sample/audit.yaml
scripts/auditctl.py pytest-adapter coverage --config evals/sample/audit.yaml
scripts/auditctl.py pytest-adapter mutate   --config evals/sample/audit.yaml
PACK="$(python3 scripts/temp_sandbox.py evals/sample --mkdir)/pack"
scripts/auditctl.py pytest-adapter pack     --config evals/sample/audit.yaml --out "$PACK"
scripts/auditctl.py pytest-adapter validate "$PACK"
```

- **Inventory** is AST-based (`test_*` functions and methods);
  listing never executes test code.
- **Baseline**: with pytest importable, the declared test
  command runs and counts come from its JUnit XML. Without
  pytest, a stdlib builtin runner executes pytest-style
  functions and unittest `TestCase` classes and records
  `runner: builtin`. Tests needing fixtures are skipped with a
  reason and confidence drops to `low`; nothing is silently
  counted as passed.
- **Coverage**: baseline re-run under `coverage run`, parsed
  from coverage.py JSON totals (percent, covered, statements,
  missing), artifact written and hashed. No coverage.py means
  `not_checked` with a reason — never an estimated number.
- **Mutation**: each `{file, find, replace}` entry must match
  exactly once; zero or multiple occurrences are rejected
  before anything is written, and paths escaping
  `working_dir` are rejected. Original bytes are restored in a
  `finally` block and proven by sha256 before == after.
  Cached modules under the root are purged before each run so
  a mutant is never masked by a stale import.
- **Pack/validate**: `evidence.json` (inventory, baseline,
  coverage, mutations) + `manifest.json` hashes; validate
  recomputes and fails on tampering.

Limits: builtin runner has no fixtures/parametrize support
(declared, confidence low); mutation verdicts use the builtin
runner even when pytest is present, so fixture-heavy suites
should treat `survived` with care.

# auditctl discover (A10, NIN-884)

Discover declares the supported scope for a repo before any
audit runs. It reads marker files only and executes no repo
code.

```bash
scripts/audit_discover.py --repo path/to/repo [--json]
# after A4b (NIN-881) merges: scripts/auditctl.py discover --repo ...
```

Report fields: detected `stacks` with their `markers`,
selected `adapters`, and per-dimension
(`inventory`/`baseline`/`coverage`/`mutation`) status:

- `supported` with adapter + confidence (`high` dedicated
  adapter, `medium` generic contract) and the reason;
- `not_checked` with confidence `none` and the reason — the
  dimension was not measured and no number is estimated.

Selection: Python markers or `test_*.py` files select the
pytest/unittest adapter (coverage via coverage.py, mutation
via config-declared patch entries). An `audit.yaml` selects
the generic adapter as fallback for any stack (baseline and
inventory; generic never mutates). A repo with neither — for
example a Go module with no `audit.yaml` — reports every
dimension `not_checked` and `supported: false`. That explicit
scope report, not a confident audit, is the correct output.

Exit code is 0 whenever the scope report was produced,
including for unsupported repos; callers must read
`supported` / per-dimension status, not just the exit code.

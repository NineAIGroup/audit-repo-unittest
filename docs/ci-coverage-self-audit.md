# CI, coverage gate, self-audit pack (NIN-880 A6, NIN-904 follow-up)

## CI
`.github/workflows/ci.yml` runs the full suite on Python 3.11/3.12:
`python -m unittest discover -s scripts -p 'test_*.py' -v` under
coverage.py (CI-only dependency; the toolkit itself stays
stdlib-only). The CI run link is the acceptance evidence for the
negative-test list (`scripts/test_a6_negative_golden.py`).

## Coverage gate
`scripts/auditctl.py coverage-gate` (wrapping
`scripts/coverage_gate.py`) enforces a per-file floor from the
coverage.py JSON report on the gate list: `checkpoint_gate.py`,
`report_pack.py`, `auditctl.py`, `audit_state.py`,
`audit_adapter.py`, `audit_pytest_adapter.py`,
`coverage_gate.py`, `self_audit_pack.py`, plus
`scripts/score_rubric.py` as `--require-if-present` — gated
automatically once NIN-891 lands, `SKIP-ABSENT` until then. A
named file missing from the report fails, so a module cannot
escape by being omitted from measurement.

Floor vs target (NIN-904): the mds goal is >=90% on
gate/pack/score modules. The enforced floor remains 80% because
measured coverage at A6 landing was checkpoint_gate.py 86.6% /
report_pack.py 82.9% (Python 3.12) — a 90% floor set without new
measurement would fail on known numbers — and the auditctl /
adapter modules were unmeasured when the list was widened. CI
passes `--target 90`, so every gated file below 90% prints a
`BELOW-TARGET` warning with its measured percentage. Raise
`--min` to 90 only when a CI run proves every gated file >=90%;
never lower the floor without reviewer approval. Demonstrate the
gate biting by running it once with `--min 101` (must exit 1) in
the PR evidence.

## Self-audit pack and release tags
`scripts/auditctl.py self-audit` writes a deterministic manifest
(sorted relative paths, sizes, sha256; no timestamps) of the
shipped toolkit, and `--verify MANIFEST` recomputes it and exits
1 on any missing/extra/changed file.

Release enforcement (NIN-904): `.github/workflows/release.yml`
is the only release path. On a `v*` tag it re-runs the full
suite and coverage gate on the tagged tree, builds the
self-audit manifest, verifies it against the tree, and only
then creates the GitHub release with `self-audit-manifest.json`
and its sha256 attached. A bare tag with no green release run
is not a release, and no release is published without the
self-audit pack. Limit, stated plainly: a workflow cannot
prevent a tag from being created; restricting tag creation and
requiring status checks are repo-settings controls (branch/tag
protection) the owner must enable — they cannot be expressed in
the workflow file. Consumers recompute the manifest and compare
hashes to prove the toolkit they ran is the toolkit released.
CI also builds and verifies the manifest on every push and
uploads it as a build artefact.

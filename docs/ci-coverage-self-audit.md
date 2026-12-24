# CI, coverage gate, self-audit pack (NIN-880 A6)

## CI
`.github/workflows/ci.yml` runs the full suite on Python 3.11/3.12:
`python -m unittest discover -s scripts -p 'test_*.py' -v` under
coverage.py (CI-only dependency; the toolkit itself stays
stdlib-only). The CI run link is the acceptance evidence for the
negative-test list (`scripts/test_a6_negative_golden.py`).

## Coverage gate
`scripts/coverage_gate.py` enforces a per-file floor on the
gate/pack+score modules (`scripts/checkpoint_gate.py`,
`scripts/report_pack.py`) from the coverage.py JSON report.
A named file missing from the report fails, so a module cannot
escape by being omitted from measurement. The enforced floor is
80% (measured at landing: checkpoint_gate.py 86.6%,
report_pack.py 82.9%, Python 3.12) with a target of 90%: raise it
as coverage improves, and never lower it without reviewer
approval. Demonstrate the gate biting by running
it once with `--min 101` (must exit 1) in the PR evidence.

## Self-audit pack
`scripts/self_audit_pack.py` writes a deterministic manifest
(sorted relative paths, sizes, sha256; no timestamps) of the
shipped toolkit. Release mechanism: run it at release time, ship
`self-audit-manifest.json` beside the release tarball, record the
manifest sha256 in the release notes (an external anchor), and let
consumers recompute and compare. CI runs it on every push and
uploads the manifest as a build artefact. No real release is cut
by this change.

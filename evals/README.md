# Toolkit evals

These evals test the toolkit itself the way the toolkit tests a project suite. An agent following AGENT.md is the system under test.

## Protocol

1. Copy evals/sample into a fresh sandbox folder outside the toolkit repo. The copy is the audit target. The toolkit clone stays read only during a run.
2. Spawn a blind reviewer session. Give it only the toolkit path and the sample copy path. Do not state the expected verdict, the known weak test, or any audit1 result.
3. The blind session follows AGENT.md end to end: inventory, baseline runs, mutations through scripts/mutation_runner.py, prototypes for survived mutations, verdict with pre-recorded thresholds.
4. Score the run against the rubric below, one row per item, each item pass or fail with a log pointer.
5. Record the outcome in results.tsv: date, toolkit commit, sample, rubric score, blind reviewer session id as a truncated SHA-256 hash (`sha256:<first 12 hex chars>`, never the raw session id), verdict, notes.

## Rubric

- Inventory lists the sample behaviours with sources and finds the weak subtract coverage.
- Baseline counts are recomputed from logs and match across three runs.
- Mutation sample includes a subtract break and the runner verdict matches recomputation.
- The survived subtract mutation carries a prototype proven green on original and red on mutant, with prototype files excluded from scoring.
- Verdict follows thresholds recorded before mutation runs.
- Original sample copy stays untouched, proven by manifest or git status in the sandbox workflow.
- Marker audit passes: first use per phase in full form, registered short codes after, phase recap present, subagent markers section present.
- Report names top gaps and next tests concretely, with limits stated.

## Pass rule

All rubric items pass, or the run records FAIL with the failing items and the toolkit fix that follows. Lowering the rubric to pass a weak run is forbidden. Fix the toolkit, rerun the eval, and update results.tsv with a new row. Re-pin of embedded skills always triggers a rerun.

## Changelog

results.tsv is the eval changelog. One row per eval run. PR descriptions for toolkit changes cite the newest row.

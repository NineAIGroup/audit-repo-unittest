# A13+A14 repeatability + cost accounting (NIN-893, NIN-901)

`scripts/repeatability.py` (stdlib only) is the deterministic
bookkeeping layer; the agent supplies commands and judgement, the CLI
counts, times and diffs.

## A13 repeatability

Pre-registered threshold (NIN-901, fixed before running — do not
tune it after seeing results): **at least 3 runs of the full suite**
(not a subset), **headline counts identical across every run**, and
**zero deviating runs**. Every record embeds the threshold, the
check result and an environment fingerprint (Python version /
implementation, platform, machine, repo HEAD when available; no
hostname, username or environment values). Wording rule: report
the observed count — `0/3 observed` — never upgrade a few clean
runs into a stability claim. Per-test outcomes come from
`--per-test-regex` (two capture groups: test id, outcome); tests
whose outcome differs across runs, or that go missing in a run,
are listed individually in `per_test_flakes`.

```sh
# Baseline N times; headline counts parsed by caller regexes.
# Unparsed counts are null + parse_confidence low — never invented.
python3 scripts/repeatability.py repeat --runs 3 \
  --cmd "python3 -m unittest discover -s scripts -p 'test_*.py' -v 2>&1" \
  --count-regex 'tests=Ran (\d+) tests' \
  --warnings-regex '(\d+) warnings' \
  --per-test-regex '^(\S+ \([^)]*\)) \.\.\. (\w+)$' \
  --shuffle-seed 42 --out run-a.json
# exit 1 unless threshold_check PASSes (>=3 runs, identical
# headlines, 0 deviating, no per-test flakes); record carries
# threshold, threshold_check.observed ("0/3 observed"),
# per_test_flakes, environment, warnings_trend.

# Classified headline diff of two runs on an unchanged repo.
python3 scripts/repeatability.py compare run-a.json run-b.json
# exit 0 identical; else each metric classified:
# count_changed / warnings_changed / unparsed_in_one_run.

# Warnings budget ratchet: budget may only fall.
python3 scripts/repeatability.py ratchet --budget 100 --warnings 98 \
  --previous-budget 120        # PASS
python3 scripts/repeatability.py ratchet --budget 130 --warnings 98 \
  --previous-budget 120        # FAIL: budget rose

# Fresh-clone install check (clone to temp, optional setup, check).
python3 scripts/repeatability.py fresh-clone --repo . \
  --cmd "python3 scripts/auditctl.py --help"
# setup result is not_checked when no --setup-cmd is given.
```

Order shuffling / parallelism: `--shuffle-seed` is recorded in the
run record and exported as `AUDIT_SHUFFLE_SEED`; whether the suite
actually shuffles (or parallelises) is the adapter's/command's
capability. If the command ignores it, say so in the report
(`not_checked`), do not claim shuffled coverage.

## A14 cost / duration ledger

Stage is a **fixed enum** — `setup | plan | core | verify |
report` — and unknown stages are rejected, so ledgers stay
comparable across runs. Each entry records its **source** (where
the figures came from, e.g. `timed-command`, `provider-billing`,
`manual`; absent = `not_checked`) and splits wall time into
**work vs waiting** (queue/approval time is waiting, not work;
`timed` records all-work with source `timed-command`). Giving
`--seconds` plus a work/wait split that does not sum to it is
rejected. **No cost-per-finding metric** is computed or rendered.

```sh
python3 scripts/repeatability.py timed --ledger cost.json \
  --stage core --agent <agent-id> --model <model-id> -- <command...>
python3 scripts/repeatability.py cost-record --ledger cost.json \
  --stage plan --work-seconds 10 --wait-seconds 2.5 \
  --source provider-billing --agent <id> --model <id> \
  [--tokens N] [--cost-usd X]
python3 scripts/repeatability.py cost-report --ledger cost.json
```

Report front page carries the rendered table next to the grade:
stage wall/work/wait times, source, agent/model identity, tokens
and cost when available. Absent token/cost/source/split data
renders `not_checked` and the total cost stays `not_checked` —
costs are never estimated into a headline. Runs (A1/A2/A3) become
cost-comparable when each keeps its own ledger over the same
fixed stage enum.

## Limits

- Counts/warnings parsing is regex-based per adapter; a suite whose
  output matches nothing yields nulls + low confidence, by design.
- Wiring into `auditctl` subcommands and the bundle schema waits for
  A4b (NIN-881) to land, to avoid parallel edits to `auditctl.py`;
  the module CLI is the stable surface meanwhile.
- Fresh-clone check clones from a path/URL the caller supplies; it
  does not prove a public install path (pip/registry) works.

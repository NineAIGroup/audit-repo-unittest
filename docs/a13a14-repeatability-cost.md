# A13+A14 repeatability + cost accounting (NIN-893)

`scripts/repeatability.py` (stdlib only) is the deterministic
bookkeeping layer; the agent supplies commands and judgement, the CLI
counts, times and diffs.

## A13 repeatability

```sh
# Baseline N times; headline counts parsed by caller regexes.
# Unparsed counts are null + parse_confidence low — never invented.
python3 scripts/repeatability.py repeat --runs 3 \
  --cmd "python3 -m unittest discover -s scripts -p 'test_*.py' 2>&1" \
  --count-regex 'tests=Ran (\d+) tests' \
  --warnings-regex '(\d+) warnings' \
  --shuffle-seed 42 --out run-a.json
# exit 1 if the command is flaky across runs (mixed pass/fail);
# record carries flakiness_rate, warnings_trend, identical_headlines.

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

```sh
python3 scripts/repeatability.py timed --ledger cost.json \
  --stage core --agent <agent-id> --model <model-id> -- <command...>
python3 scripts/repeatability.py cost-record --ledger cost.json \
  --stage plan --seconds 12.5 --agent <id> --model <id> \
  [--tokens N] [--cost-usd X]
python3 scripts/repeatability.py cost-report --ledger cost.json
```

Report front page carries the rendered table next to the grade:
stage wall times, agent/model identity, tokens and cost when
available. Absent token/cost data renders `not_checked` and the
total cost stays `not_checked` — costs are never estimated into a
headline. Runs (A1/A2/A3) become cost-comparable when each keeps its
own ledger with the same stage names.

## Limits

- Counts/warnings parsing is regex-based per adapter; a suite whose
  output matches nothing yields nulls + low confidence, by design.
- Wiring into `auditctl` subcommands and the bundle schema waits for
  A4b (NIN-881) to land, to avoid parallel edits to `auditctl.py`;
  the module CLI is the stable surface meanwhile.
- Fresh-clone check clones from a path/URL the caller supplies; it
  does not prove a public install path (pip/registry) works.

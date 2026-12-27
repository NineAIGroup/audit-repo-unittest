# auditctl unified contract (NIN-904)

`scripts/auditctl.py` is the single entry point. Docs, CI and the
playbook point at auditctl; wrapped scripts
(`checkpoint_gate.py`, `report_pack.py`, `audit_adapter.py`,
`audit_pytest_adapter.py`, `audit_discover.py`,
`mutation_runner.py`, `audit_state.py`, `coverage_gate.py`,
`self_audit_pack.py`) print a stderr warning when invoked
directly, because direct invocation bypasses auditctl preflight.
The warning is not a security boundary — anyone who can run the
script can ignore it or spoof the `AUDITCTL_WRAPPED=1` marker
auditctl sets — but the bypass is never silent, and a formal
claim needs the preflight fingerprint (see
`auditctl.py preflight --receipt FILE`) in its evidence.

## Commands

```bash
scripts/auditctl.py preflight ...        # fail-closed checks
scripts/auditctl.py gate ...             # checkpoint_gate.py
scripts/auditctl.py pack ...             # report_pack.py
scripts/auditctl.py adapter ...          # audit_adapter.py
scripts/auditctl.py pytest-adapter ...   # audit_pytest_adapter.py
scripts/auditctl.py discover ...         # audit_discover.py
scripts/auditctl.py coverage-gate ...    # coverage_gate.py
scripts/auditctl.py self-audit ...       # self_audit_pack.py
scripts/auditctl.py init|status|resume|begin|complete|fail ...
scripts/auditctl.py <phase> ...          # state machine run
```

## Exit codes (all commands)

| Code | Meaning |
|---|---|
| 0 | ok / PASS |
| 1 | check or validation FAIL |
| 2 | usage error, or tampered/corrupt state |
| 3 | not_implemented / wrapped module absent in this checkout |

Without `--json`, wrapped output and exit codes pass through
unchanged (backward compatible).

## JSON envelope

`auditctl.py --json <command> ...` (flag before the command)
prints exactly one JSON object:

```json
{"command": "preflight", "ok": true, "exit_code": 0,
 "result": { "...": "wrapped JSON, or stdout text" },
 "stderr": ""}
```

- `result` is the wrapped command's parsed JSON when it emits
  JSON (preflight fingerprint, state, adapters, discover —
  auditctl injects their `--json`), otherwise its stdout text
  (gate/pack human output).
- Argparse usage errors become exit 2 in the envelope, `--help`
  exit 0; neither propagates as a traceback/SystemExit.
- A wrapped exit code outside 0/1/2/3 maps to 1 and keeps the
  original in `raw_exit_code`.

## State transitions

The state machine owns transition order: `begin <phase>` refuses
(exit 1, refused attempt recorded in the hash-chained history)
while any earlier phase is not done. Out-of-order advance is not
a silent path.

## Tool identity

A bundle's `tool.binary_sha256` is a source-tree hash over the
whole `scripts/` tree, discovered dynamically, so editing
auditctl or an adapter — not only gate/pack logic — changes the
pinned identity. Pre-NIN-904 bundles hashed only
`checkpoint_gate.py` + `report_pack.py`; validating one warns
that hash coverage differs.

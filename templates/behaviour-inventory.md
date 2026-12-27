# Behaviour inventory

Source ranking: documented (spec, README, design docs, invariant comments)
over asserted (existing test names) over inferred (code reading). Mark
inferred behaviour as inferred, with confidence.

Counting method for totals quoted from this table: state it before the
numbers, for example data rows in this table, with_no_test counts rows
whose evidence cell contains the text none found. Note when the rule
stays narrow.

| Behaviour | Source | Risk if it breaks | Existing test evidence |
|---|---|---|---|
| <e.g. Rule A: unmapped Backlog queues one event> | <documented, AGENT.md:52> | <duplicate work / missed work / silent no-op> | <test file:line / none found> |
| <> | <asserted, test name> | <> | <> |
| <> | <inferred, src/file:line, confidence medium> | <> | <> |

## Boundary probes

One row per probe (see AGENT.md "Boundary probes"). Negative
results stay: a `no-finding` row still records what was observed.
No row means not probed.

| Entry | Trigger file:line | Equivalence class | Input shape | Contract source | Observed | Existing test evidence | Disposition |
|---|---|---|---|---|---|---|---|
| <> | <> | absent / explicit_null / correct_type_empty / wrong_type_falsy / wrong_type_truthy / nested_wrong_shape / empty_collection / key_absent / empty_value / fallback_exhausted | <> | documented / asserted / inferred / none — owner decision | <> | <test file:line / none found> | finding / no-finding / blocked-owner-decision |

Checklist while filling this in:

- [ ] Every command, route, controller and entry point listed.
- [ ] Non-code executables listed: hooks, scripts, service units, CI.
- [ ] Every exclusion or inclusion list checked value by value against
      fixtures.
- [ ] Duplicated logic listed once per copy.
- [ ] Config values, defaults and env overrides listed.
- [ ] State files: stale, malformed, missing and already-done cases.
- [ ] Error paths: external down, auth fail, malformed output.
- [ ] Every structured entry point (params/config/payload) has
      falsy-matrix boundary-probe rows: absent, explicit null,
      correct-type empty, wrong-type falsy per type, wrong-type
      truthy, nested wrong shape — negative results recorded.
- [ ] Every lookup / index / fallback chain has empty-collection
      boundary-probe rows: empty collection, key/match absent,
      key present with empty value, fallback exhausted, single
      element, multiple-element ordering/tie — negative results
      recorded.

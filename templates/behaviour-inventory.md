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

Edge-input checklist (`edge-input-v1`, see AGENT.md "Edge-input
probe checklist"): one line per item, exactly one status each.
`probed` needs an evidence pointer to the boundary-probe row(s)
above; `not_applicable` needs a reason tied to the target's shape.
The rows are the evidence; this table is the coverage declaration.

| Item | Status | Evidence pointer (probed) / reason (not_applicable) |
|---|---|---|
| falsy_null | probed / not_applicable | <> |
| falsy_false | probed / not_applicable | <> |
| falsy_zero | probed / not_applicable | <> |
| falsy_empty_string | probed / not_applicable | <> |
| falsy_empty_list | probed / not_applicable | <> |
| falsy_empty_object | probed / not_applicable | <> |
| empty_collection_lookup | probed / not_applicable | <> |
| empty_map_lookup | probed / not_applicable | <> |
| empty_string_key_lookup | probed / not_applicable | <> |
| type_confusion_bool_int | probed / not_applicable | <> |
| type_confusion_string_number | probed / not_applicable | <> |
| type_confusion_object_array | probed / not_applicable | <> |
| missing_field_vs_null_field | probed / not_applicable | <> |
| boundary_min | probed / not_applicable | <> |
| boundary_max | probed / not_applicable | <> |
| boundary_off_by_one | probed / not_applicable | <> |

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
- [ ] Every `edge-input-v1` item above is marked exactly once:
      `probed` with an evidence pointer to probe rows, or
      `not_applicable` with a reason — no item left blank.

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

Checklist while filling this in:

- [ ] Every command, route, controller and entry point listed.
- [ ] Non-code executables listed: hooks, scripts, service units, CI.
- [ ] Every exclusion or inclusion list checked value by value against
      fixtures.
- [ ] Duplicated logic listed once per copy.
- [ ] Config values, defaults and env overrides listed.
- [ ] State files: stale, malformed, missing and already-done cases.
- [ ] Error paths: external down, auth fail, malformed output.

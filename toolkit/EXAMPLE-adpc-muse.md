# Worked example: adpc-muse, 2026-12-18

One real run of this playbook. TypeScript and Node, Vitest, a Linear
watcher CLI with poll rules, a local event queue, a daemon and a shell
hook. Numbers below are from that run's logs.

## Premise correction

The owner believed the project might have no unit tests. A read-only
inventory found `test/adpc-muse.test.ts`: 418 lines, 18 cases, 95
assertions, plus a fake Linear CLI fixture. The audit question changed
from "write tests from nothing" to "do these 18 guard what matters".
Attacking the premise first saved the whole report from being wrong.

Baseline in an isolated copy: three runs of `npm test`, 18 of 18 each,
about 6.4 to 7.0 seconds. Typecheck and build exit 0. Removing the build
directory and rerunning gave 17 passed, 1 skipped, exit 0. The only
daemon test skipped silently on a fresh clone. That probe became a
finding on its own.

## One killed mutation

M01 disabled the already-mapped skip in Rule A, the guard that stops a
second chat being opened for the same issue. The Rule A test failed:
expected queued `["NIN-1"]`, got `["NIN-1", "NIN-2"]`. Killed, for the
right reason. Core behaviour was genuinely guarded.

Five of twelve mutations were killed this way: mapped skip, Agent-status
ignore, own-comment ignore, assigned-issues pagination, config not
overwritten.

## One survived mutation

M04 disabled the watermark check that stops an acknowledged comment being
queued again. All 18 tests stayed green.

Why the existing test missed it: its second poll ran while the event was
still pending, so a different guard, pending dedup, caught the duplicate.
After acknowledging, the test added a newer comment before polling again.
The one scenario only the watermark protects, ack then poll the same
comment, was never run. If that guard breaks in production, the agent
wakes, acks, wakes again on the same comment, and burns quota each cycle.

A prototype test for exactly that scenario passed on the original code
and failed against the mutant. That turned the suggestion into evidence.

Seven of twelve mutations survived: the watermark, a Canceled status
missing from fixtures, backlog pagination, comment ordering, a config
value masked by its default, stale-pid status, and stop not killing a
stranger pid. Each got a prototype that was green on the original and red
only against its mutant. Separately, a 129-line shell hook with wake and
revival logic had zero tests, found by scanning non-code executables.

## How the verdict was reached

Verdict: useful with important gaps.

Not Decorative: core poll rules were killed by tests, assertions were mostly
exact, and the mock boundary was right, a fake CLI subprocess instead of
mocking internals. Not strong: seven survived mutations included
quota-burning and kill-the-wrong-process paths, one critical surface had
zero tests, and the daemon test could skip silently. The numbers are in
the report so a reader can place the boundary elsewhere.

## What the trial changed in the playbook

- Scan non-code executables. The hook was invisible to a source-only scan.
- Probe silent skips by removing build output.
- Overlapping guards mask each other. Design scenarios where only one
  guard can save you.
- Check every list value against fixtures. Five exclusions, four tested.
- Twin implementations need twin tests. Two pagination loops, one tested.
- Fixture values equal to defaults mask config bugs. Use non-defaults.
- Read why a mutation was killed. One kill was a byte-exact formatting
  accident, not value protection.
- Log a baseline command that never ran as never ran, then rerun it.

## Limits of this example

One project, one language, one framework, twelve mutations chosen by
judgement. Real external service, real system service and real reboot
were not tested, by boundary. Nothing here proves the method transfers
unchanged to a large monorepo or a different stack. It proves the method
produced evidence instead of opinion once, and where it nearly missed.

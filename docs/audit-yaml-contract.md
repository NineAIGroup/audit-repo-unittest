# audit.yaml Test Command Contract + generic adapter (A5a, NIN-882)

A repo under audit declares how its tests run; changing the
config, not the toolkit, is how a new stack is supported.

```yaml
version: 1
working_dir: .                 # relative to audit.yaml
timeout: 600                   # seconds per command
env_allowlist: [PATH, LANG]    # only these vars reach the child
setup:                         # optional
  command: [sh, -c, "echo setup-ok"]
list_tests:                    # optional, one test name per line
  command: [cat, tests.txt]
test:                          # required
  command: [sh, run.sh]
coverage:                      # optional
  command: [...]
  artifact: coverage.json
  format: coverage-json
counts:                        # optional
  format: tap                  # junit | tap | jsonlines | regex | none
  source: stdout               # stdout | stderr | <artifact path>
  pattern: "ran (?P<total>\\d+) tests"   # regex format only
artifacts: [results.tap]       # hashed into the evidence
```

Commands are argv lists (executed without a shell) or strings
(shlex-split). The reader is a small stdlib YAML subset: nested
mappings, scalar lists, lists of mappings, inline lists,
plain/quoted scalars. Anchors, block scalars and tabs are
rejected with an error, never misparsed. Unknown keys are
rejected so a typo cannot silently disable a check.

## Generic adapter

```bash
scripts/auditctl.py adapter inventory --config evals/script-harness/audit.yaml
scripts/auditctl.py adapter baseline  --config evals/script-harness/audit.yaml
PACK="$(python3 scripts/temp_sandbox.py evals/script-harness --mkdir)/pack"
scripts/auditctl.py adapter pack      --config evals/script-harness/audit.yaml --out "$PACK"
scripts/auditctl.py adapter validate  "$PACK"
# after A4b merges, also: scripts/auditctl.py adapter <same args>
```

Rules that keep the evidence honest:

- Pass/fail is the exit code. Counts come only from the
  declared parser (JUnit XML, TAP, JSON lines, or a regex with
  named `total`/`passed`/`failed`/`skipped` groups).
- If counts cannot be parsed, the record has `counts: null`
  and `confidence: "low"`. Numbers are never estimated.
- No `list_tests` command means inventory is `not_checked`
  with a reason, not an empty list pretending to be complete.
- Only `env_allowlist` variables reach the child process. The
  evidence records an env fingerprint (sha256 over allowlisted
  names+values); values themselves are never recorded.
- Every command record carries command, cwd, env fingerprint,
  exit code, duration, counts/confidence and stdout/stderr
  tails; declared artifacts are recorded with sha256 + size
  (or `present: false`).
- `pack` writes `evidence.json` + `manifest.json` (sha256 per
  file); `validate` recomputes hashes and fails on tampering.

Sample: `evals/script-harness/` — a plain shell harness with
no test framework, driven by config alone. Its TAP output is
3 total / 2 passed / 1 skipped, hand-recountable in `run.sh`.

Limits: timeouts kill the command and record `timed_out: true`
with `exit_code: null`; coverage command/artifact are declared
in the contract but executing coverage is the stack adapter's
job (A5b for Python).

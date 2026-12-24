#!/usr/bin/env python3
"""No-framework script harness: print PASS/FAIL per check, exit code
is the verdict (0 = all pass, 1 = any fail). No test framework, no
assertions library, no coverage hook -- that is the point of A3b.

Deliberate gap: B2 punctuation stripping is only checked with a
trailing '!' that split() would drop anyway, so mutation M2
(keep punctuation) is expected to SURVIVE and become a finding.
"""
import sys

from app import clamp, initials, parse_port, slugify

CHECKS = []


def check(name, got, want):
    CHECKS.append((name, got, want))


check("B1 slugify joins with dash", slugify("Hello World"), "hello-world")
check("B1 slugify collapses spaces", slugify("a  b"), "a-b")
check("B2 slugify trailing punctuation", slugify("hello!"), "hello")
check("B3 clamp above hi", clamp(99, 0, 10), 10)
check("B3 clamp below lo", clamp(-5, 0, 10), 0)
check("B3 clamp inside", clamp(5, 0, 10), 5)
check("B4 parse_port ok", parse_port("8080"), 8080)
try:
    parse_port("70000")
    check("B4 parse_port rejects >65535", "no error", "ValueError")
except ValueError:
    check("B4 parse_port rejects >65535", "ValueError", "ValueError")
check("B5 initials", initials("ada lovelace"), "A.L")


def main():
    failed = 0
    for name, got, want in CHECKS:
        if got == want:
            print(f"PASS: {name}")
        else:
            failed += 1
            print(f"FAIL: {name}: got {got!r} want {want!r}")
    print(f"checks: {len(CHECKS) - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

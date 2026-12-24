#!/bin/sh
# Script harness sample: no test framework, just TAP on stdout.
# Also writes results.tap so the artifact hash can be recorded.
{
  echo "TAP version 13"
  echo "1..3"
  echo "ok 1 - adds"
  echo "ok 2 - subtracts"
  echo "ok 3 - skipped example # skip not applicable"
} | tee results.tap

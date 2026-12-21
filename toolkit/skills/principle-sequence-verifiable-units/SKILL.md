---
name: principle-sequence-verifiable-units
description: "Apply to multi-step work (sweeps, migrations, runs of similar edits) and to how you stack commits and PRs. Break work into small units that each end in a verifiable state, check each before the next, and order delivery so the sequence proves itself to a reviewer."
disable-model-invocation: true
---

<!--
Provenance: adapted from backnotprop/pstack skills/principle-sequence-verifiable-units/SKILL.md at commit f2dd90409226e7c4a5e8c5d7f989ac78c5b2efe5.
Copied 2026-12-21. Copyright (c) 2026 Lauren Tan. MIT licence: see LICENSE-pstack.txt beside this file.
Re-pin rule: a new upstream pin is new content. Re-review the diff and rerun toolkit/evals before adopting it.
Adaptation notes for this file live in SOURCES.md in the parent folder.
-->

# Sequence work into verifiable units

Order work as small units that each end in a state you can check, and do not advance until the current one is green.

In a sweep, migration, or run of similar edits, each unit is a bracket: known-good state, one change, run the check, proceed. Run the per-unit check even when a tool does the edits.

Deliver in the order that proves the work: the failing test first, then the fix. The subtraction before the reshape. The baseline before the treatment. Each commit lands on its own.

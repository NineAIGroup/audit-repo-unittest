---
name: principle-attack-the-premise
description: "Apply when two or more fixes that share one premise have failed the same gate. Write the premise down and test it directly before you write another fix that assumes it."
disable-model-invocation: true
---

<!--
Provenance: adapted from backnotprop/pstack skills/principle-attack-the-premise/SKILL.md at commit f2dd90409226e7c4a5e8c5d7f989ac78c5b2efe5.
Copied 2026-12-21. Copyright (c) 2026 Lauren Tan. MIT licence: see LICENSE-pstack.txt beside this file.
Re-pin rule: a new upstream pin is new content. Re-review the diff and rerun toolkit/evals before adopting it.
Adaptation notes for this file live in SOURCES.md in the parent folder.
-->

# Attack the Premise

When two or more fixes that share one premise have failed the same gate, suspect the premise, not the fixes.

- Write the premise down: the one sentence every failed fix assumed.
- Test it before the next fix. Find an observation that would come out differently if the premise were false, and make it. Look at how the failures are distributed, not only at how large they are.
- If the evidence contradicts the premise, look for what the failures share that it did not predict. If one part always lands on the losing side, change what puts it there instead of adding a mechanism that cleans up after it.

Do not start the next fix before the premise is written down and tested.

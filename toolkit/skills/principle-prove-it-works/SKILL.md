---
name: principle-prove-it-works
description: "Apply after completing a task, before declaring done. Verify against the real artifact (run the feature, read the actual value, inspect the diff), not a proxy, self-report, or 'it compiles.'"
disable-model-invocation: true
---

<!--
Provenance: adapted from backnotprop/pstack skills/principle-prove-it-works/SKILL.md at commit f2dd90409226e7c4a5e8c5d7f989ac78c5b2efe5.
Copied 2026-12-21. Copyright (c) 2026 Lauren Tan. MIT licence: see LICENSE-pstack.txt beside this file.
Re-pin rule: a new upstream pin is new content. Re-review the diff and rerun toolkit/evals before adopting it.
Adaptation notes for this file live in SOURCES.md in the parent folder.
-->

# Prove It Works

Verify every output by checking the real thing directly: run the feature, read the actual value, inspect the diff. Proxies (file mtimes, self-reports, cached output, "it compiles") do not count. When a check fails, suspect the observation method before the system.

Script the check when you can. A deterministic script that reruns the comparison beats a one-time look. Keep its output where the human can see it, and commit it only when the trail must be auditable later.

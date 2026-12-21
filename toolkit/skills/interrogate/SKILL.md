---
name: interrogate
description: "Use for \"interrogate\", \"adversarial review\", \"multi-model review\", \"challenge this\", \"stress test this code\", \"find blind spots\", or \"tear this apart\". Adversaries try to break a change or design, and only findings proven by a run survive."
disable-model-invocation: true
---

<!--
Provenance: adapted from backnotprop/pstack skills/interrogate/SKILL.md at commit f2dd90409226e7c4a5e8c5d7f989ac78c5b2efe5.
Copied 2026-12-21. Copyright (c) 2026 Lauren Tan. MIT licence: see LICENSE-pstack.txt beside this file.
Re-pin rule: a new upstream pin is new content. Re-review the diff and rerun toolkit/evals before adopting it.
Adaptation notes for this file live in SOURCES.md in the parent folder.
-->

# Interrogate

Adversaries try to break a change or a design. A finding survives only when a run proves it. Report the findings. Do not apply fixes.

## Frame

State the intent in your own words, from the user message, the commits, and the PR description. Ask the user when the intent is unclear.

## Fan out

Spawn adversaries as independent subagent sessions, one per risk area under review. Keep each adversary read only on the original code: repro commands run in the sandbox copy or a separate worktree the adversary creates, never against the original tree. Give each adversary the scope, the intent, and this brief:

> Break this change. Prove each finding with a run against the real code, such as a failing test, a repro script, or command output that shows the wrong behavior. For a design or plan, run a prototype or probe the current tree. Keep repros in your own worktree. Report each finding with a title, the exact command, the output it printed, and the output the intent requires. Leave out anything you did not run. That covers style, naming, structure, and risks that need a future change to matter. No findings is a valid result.

## Verify

Verify each finding by rerunning its command yourself and reading the output. Keep a finding when the output shows the failure and the failure breaks the intent. Drop the rest. Merge findings that share a root cause.

Adversaries find different failures, so the verdict keeps every verified finding, not one adversary list.

## Output

- **Intent**: the restatement.
- **Findings**: for each verified finding, the command, its output, how it breaks the intent, and the adversaries that found it. Say "no verified findings" when none survive.
- **Dropped**: for each adversary, the count of dropped findings and why.

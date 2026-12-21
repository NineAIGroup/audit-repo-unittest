# Embedded skill sources

These files are vendored copies of selected Agent Skills from the pstack project, adapted for use inside this toolkit with no harness-specific prerequisites.

Upstream: https://github.com/backnotprop/pstack
Pinned commit: f2dd90409226e7c4a5e8c5d7f989ac78c5b2efe5
Copied: 2026-12-21
Licence: MIT. Copyright (c) 2026 Lauren Tan. Full text in LICENSE-pstack.txt beside this file. The pstack licence holder differs from this toolkit repository licence holder; both apply to their own material.

Frontmatter note: upstream files carry disable-model-invocation true. Meaning for this toolkit: these are explicit-use playbooks. Load a skill when an audit phase names it or when the user invokes it. Nothing here registers itself into any agent harness.

## Files

| File | Upstream lines | Adaptation in this toolkit |
|---|---|---|
| interrogate/SKILL.md | 31 | Arena fan-out rewritten as generic independent checkpoint subagents running read only on the original. The in-your-own-words external skill reference is inlined as a frame step. Worktree and model routing instructions generalised. |
| tdd/SKILL.md | 42 | Rubric kept. Audit-scope note added at the top: audit-only runs do not apply the production fix step unless the user separately asked for fixes. |
| show-me-your-work/SKILL.md | 82 | Transcript paths generalised to whatever session directory the harness names, with a logs-and-timestamps fallback. Cross-vendor reviewer clause relaxed to independent reviewer with same-vendor declaration. poteto-mode reference removed. Helper reference pointed at toolkit/scripts/decision_log.py. |
| unslop/SKILL.md | 40 | Kept near-verbatim. Rule 26 bans the word harness as an abstract noun, so toolkit prose avoids that word and the word surface in favour of concrete names. |
| principle-prove-it-works/SKILL.md | 11 | Kept near-verbatim. Cited by AGENT.md checkpoint and evidence rules. |
| principle-attack-the-premise/SKILL.md | 15 | Kept near-verbatim. Cited by AGENT.md Phase 1 premise testing. |
| principle-test-behavior-not-implementation/SKILL.md | 16 | Kept near-verbatim. Cited by the qualified test rubric, including the refactor-survival half of the check. |
| principle-sequence-verifiable-units/SKILL.md | 13 | Kept near-verbatim. Cited as the basis for checkpoint gates. |
| principle-encode-lessons-in-structure/SKILL.md | 11 | Kept near-verbatim. Cited where runner defaults and gates encode lessons from trial runs. |

## Re-pin rule

A new upstream pin is new content. Before adopting one: diff every changed file, re-review adaptations, rerun toolkit/evals, and update the table and licence file in the same commit. Do not silently pull upstream changes into these copies.

## Upstream install (optional)

Installing upstream pstack into a harness remains possible for people who want the full 60-skill set there. This toolkit does not need it. Audit runs in the field used only the embedded copies plus the AGENT.md appendix fallback, and the appendix is a summary. On any conflict between appendix summary and embedded skill text, the embedded text wins.

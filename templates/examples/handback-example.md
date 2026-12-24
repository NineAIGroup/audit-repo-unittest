# Example handback — real small task: A12 playbook adoption demo (NIN-892)

Delivered: provable-delivery skill draft + handback template + handback_check validator
Verdict: content complete for review / Formal: no checkpoint bundle run for this demo, proof level L0
Evidence: skills/provable-delivery/SKILL.md · bundle sha256 57c97eabe1227d52ee65ed388f94c1add9154a0950ec3b2957f66cb130d91e7f · anchor none (L0)
Key numbers: 12 persona rules, 5 gates (CP-A..CP-D + anchor), 7 mandatory handback fields
Deviations: none
Not checked / limits: persona not yet approved by Human; A4b checkpoint wiring and A8-L1 anchor not merged, so no L1 claim; skill loadability checked by frontmatter parse in tests, not by a live agent session
Next action needed from you: approve or amend the persona draft (Human decision)

## Claim–evidence

| Claim | Evidence | How to check without me |
|---|---|---|
| Skill file is the hashed artifact | sha256 57c97eabe1227d52ee65ed388f94c1add9154a0950ec3b2957f66cb130d91e7f for skills/provable-delivery/SKILL.md | run sha256sum on the file and compare |
| Handback validator accepts a complete handback | python3 scripts/handback_check.py templates/examples/handback-example.md exit 0 | rerun the command |
| Validator rejects an incomplete handback | negative tests in scripts/test_handback_check.py (missing limits, L1 without anchor, empty evidence cell) | run python3 -m unittest scripts.test_handback_check from repo root, or discover in scripts/ |

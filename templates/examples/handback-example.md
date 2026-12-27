# Example handback — real small task: A12 playbook adoption demo (NIN-892, format updated NIN-900)

Delivered: provable-delivery skill draft + handback template + handback_check validator
Tier: lite — reason: small reversible internal demo task (playbook adoption), L0 labelled
Author: A12 adoption demo author
Reviewer: none (independence: none, lite L0)
Task anchor: issue NIN-892 · PR #22 · base cf6b850215b2f470944bddfbb9cdaa15cc76c515 · head 4a9e7b61f5dd57ba686e698db08b5c2712b14e45
Verdict: content complete for review / Formal: no checkpoint bundle run for this demo, proof level L0
Evidence: skills/provable-delivery/SKILL.md · bundle sha256 a87ab36ae75b39fde2e3e993b108952fb3f1edcad90d5d1c273ba1cb153b426f · anchor none (L0)
Key numbers: 12 persona rules, 5 gates (CP-A..CP-D + anchor), 13 mandatory handback fields, 2 tiers (lite/full), 0/3 tracked deliveries
Cost: not_checked (demo had no cost ledger)
Deviations: none
Decisions needed: approve or amend the persona draft (owner: 陳皮)
Not checked / limits: persona not yet approved by Human, so draft/opt-in only; handback_check not wired into the CP-D advance path; skill loadability checked by frontmatter parse in tests, not by a live agent session; comparing an anchor receipt against its external host remains a human step
Next action needed from you: approve or amend the persona draft; until then the skill stays opt-in

## Claim–evidence

| Claim | Evidence | How to check without me |
|---|---|---|
| Skill file is the hashed artifact | sha256 a87ab36ae75b39fde2e3e993b108952fb3f1edcad90d5d1c273ba1cb153b426f for skills/provable-delivery/SKILL.md | run sha256sum on the file and compare |
| Handback validator accepts a complete handback | python3 scripts/handback_check.py templates/examples/handback-example.md exit 0 | rerun the command |
| Validator rejects incomplete or over-claimed handbacks | negative tests in scripts/test_handback_check.py (missing limits, L1 without a verifying receipt, L2 claim, full tier at L0, empty evidence cell) | run python3 -m unittest scripts.test_handback_check from repo root, or discover in scripts/ |
| Adoption tracking started, no delivery counted yet | docs/provable-delivery-adoption.tsv carries the header only, 0 data rows | count the lines in the file; first row lands at the first real delivery after merge |

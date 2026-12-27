# Handback template (A12 / NIN-892, lite/full NIN-900)

Copy, fill every field, then validate:
`python3 scripts/handback_check.py <your-handback.md>` (exit 0 = complete).
Placeholder text (`<...>`, `TODO`, `TBD`) fails validation on purpose.

Tier: lite = small, reversible, internal (L0 acceptable, labelled;
reviewer may be none, labelled). Full = audit, external,
irreversible, money or privacy (all gates, proof level L1 or
above, reviewer independence at least session, reviewer ≠ author).
Tier is chosen by task nature, not convenience; downgrading a full
task to lite is a deviation — record reason and accepting owner.
An L1 claim needs a local anchor receipt file named in Evidence
with the exact syntax `anchor receipt <path>` (path resolved
relative to this handback file's directory, then the working
directory); the checker parses the receipt and verifies its bundle
hash against Evidence. A receipt URL alone does not support L1.
L2 must not be claimed yet (design only). Cite tool identity
(name, version/commit, hash) in Evidence or the claim–evidence
table. Decisions needed lists decisions not yet taken, each with
its owner — never write a Human decision as already decided.

Delivered: <what was delivered>
Tier: <lite|full> — reason: <why this tier, by task nature>
Author: <identity>
Reviewer: <identity> (independence: <none|session|model|vendor|human>)
Task anchor: issue <ID or URL> · PR <#n or URL, or none (reason)> · base <commit sha> · head <commit sha>
Verdict: <content verdict> / Formal: <gate result>, proof level L0
Evidence: <pack path or URL> · bundle sha256 <64-hex> · anchor <receipt local path, or: none (L0)>
Key numbers: <recomputed numbers, each traceable to packed evidence>
Cost: <duration/tokens/money + ledger reference, or not_checked (reason)>
Deviations: <none, or list with impact>
Decisions needed: <none, or decision (owner: name); ...>
Not checked / limits: <what was not checked; what the proof does not cover>
Next action needed from you: <none, or the specific action>

## Claim–evidence

| Claim | Evidence | How to check without me |
|---|---|---|
| <claim> | <artifact+hash / command+exit code / source+citation> | <independent check> |

## Deviation records (delete section only if Deviations: none;
## keeping records while claiming none fails validation)

Deviation: <what, when, phase>
Impact: <affected results>
Correction: <rerun / restart / accept with reason>
Evidence: <preserved failed attempt path + hash>

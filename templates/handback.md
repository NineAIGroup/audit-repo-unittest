# Handback template (A12 / NIN-892)

Copy, fill every field, then validate:
`python3 scripts/handback_check.py <your-handback.md>` (exit 0 = complete).
Placeholder text (`<...>`, `TODO`, `TBD`) fails validation on purpose.

Delivered: <what was delivered>
Verdict: <content verdict> / Formal: <gate result>, proof level L0
Evidence: <pack path or URL> · bundle sha256 <64-hex> · anchor <receipt URL/commit, or: none (L0)>
Key numbers: <recomputed numbers, each traceable to packed evidence>
Deviations: <none, or list with impact>
Not checked / limits: <what was not checked; what the proof does not cover>
Next action needed from you: <none, or the specific decision>

## Claim–evidence

| Claim | Evidence | How to check without me |
|---|---|---|
| <claim> | <artifact+hash / command+exit code / source+citation> | <independent check> |

## Deviation records (delete section only if Deviations: none)

Deviation: <what, when, phase>
Impact: <affected results>
Correction: <rerun / restart / accept with reason>
Evidence: <preserved failed attempt path + hash>

# Handback template (provable-delivery, NIN-892 draft)

Copy, fill every field. An empty field is a deviation, not a
formatting choice. Proof level: L0 self-reported, L1 external
anchor, L2 trusted timestamp + signature.

```text
Delivered: <what>
Verdict: <content verdict> / Formal: <CP-A..CP-D results, proof level L0|L1|L2>
Evidence: <pack path or URL> · bundle sha256 <hash> · anchor <receipt or PENDING>
Key numbers: <recomputed; each traceable to packed evidence>
Deviations: <none | list with impact>
Not checked / limits: <list>
Next action needed from you: <none | specific decision>
```

## Claim–evidence

| Claim | Evidence (path+hash / command+exit / source+quote) | Check without me |
|---|---|---|
|  |  |  |

## Gates

| Gate | Result (PASS/FAIL/PENDING/skipped=deviation) | Reviewer (≠ author, independence level) | Evidence pointer |
|---|---|---|---|
| CP-A plan |  |  |  |
| CP-B setup |  |  |  |
| CP-C core |  |  |  |
| CP-D deliverable |  |  |  |
| Handback anchor |  |  |  |

## Deviations

```text
Deviation: <what, when, phase>
Impact: <results it could affect>
Correction: <rerun / restart / accept with reason>
Evidence: <preserved failed attempt path + hash>
```

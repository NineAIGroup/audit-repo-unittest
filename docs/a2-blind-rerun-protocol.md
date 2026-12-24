# A2 blind rerun protocol (NIN-890) — NOT_RUN

**Status: protocol + harness ready; the blind rerun has NOT been
performed.** The second operator is not yet assigned (arranged by
米米同學; must not be the seq2 operator), and A12 playbook
finalisation (persona approval) + A11 evidence completeness are
dependencies. Nothing in this PR claims A2 tolerances are met.

## Protocol

1. **Register (before any audit work).** Coordinator runs
   `blind_rerun.py init` with the second operator's identity, the
   seq2 operator's identity (init refuses if they match), target
   repo, and the playbook/config the operator may use (sha256
   pinned). Tolerances are pre-registered in the state:
   P0/P1 overlap ≥ 80%, same grade, |score delta| ≤ 5.
2. **Blind audit.** The operator re-audits `atcp-poc_python311`
   using only the pinned playbook/config. They must not read seq2
   findings. The harness cannot prove what the operator read; the
   attestation + freeze ordering is the evidence, and that limit is
   stated in every report.
3. **Freeze.** `blind_rerun.py freeze` hashes + timestamps the
   findings JSON (`templates/blind-findings-skeleton.json` shape).
   A second freeze is refused; a changed findings file invalidates
   the diff. Anchor the freeze hash externally (A8-L1) when
   available to upgrade proof level beyond L0.
4. **Diff (only after freeze).** `blind_rerun.py diff` against the
   seq2 findings: P0/P1 overlap %, grade equality, score delta,
   mutation-set diff. Every non-overlapping P0/P1 finding must be
   classified `missed` / `false_positive` / `judgement` in a
   classifications JSON, or the diff FAILs. Disputes go to Human.
5. **Report.** Blind pack + anchor receipt + diff record. Verdict
   states tolerances met/not met with the numbers; a FAIL is
   reported as FAIL with classifications, not repainted.

## Demo in this PR (synthetic, labelled)

Tests drive init → freeze → diff on synthetic findings, including
the refusal paths: same operator, diff before freeze, second
freeze, post-freeze tampering, unclassified non-overlap, overlap
below 80%. Synthetic data proves the harness mechanics only; it is
not a blind rerun and carries no A2 evidence weight.

## Pending before a real run

- [ ] Second operator assigned (米米同學 to arrange; ideally a
      different model/vendor, per 02 A2)
- [ ] A12 playbook finalised (persona approval pending 陳皮)
- [ ] A11 evidence-completeness merged, so the blind pack is
      self-contained
- [ ] Seq2 findings exported to the findings JSON shape for diffing
- [ ] A8-L1 anchor available for the freeze hash (else L0, stated)

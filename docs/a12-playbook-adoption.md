# A12 provable-delivery playbook adoption (NIN-892) — DRAFT pending 陳皮批

Status: **draft.** Persona changes need human approval before this
becomes a default skill. This PR adds the skill file and handback
template for review; it does not adopt the persona.

## What

- `skills/provable-delivery/SKILL.md`: 03 playbook adopted into the
  repo skills layout (frontmatter like the embedded skills,
  `disable-model-invocation: true` = explicit load only, matching
  `skills/SOURCES.md` convention). Gates wired to checkpoint:
  plan→CP-A, setup→CP-B, core→CP-C, deliverable→CP-D,
  handback→anchor. Handback format, claim–evidence table,
  deviation record, proof levels L0/L1/L2, and next-3-deliveries
  deviation/silent-skip tracking are in the skill.
- `templates/handback.md`: fill-in handback with gates table.
- `scripts/test_provable_delivery_skill.py`: structural checks
  (frontmatter, gate mapping, handback fields, proof levels) so a
  later edit cannot silently drop a required section.

## Demo delivery (this PR itself, small real task)

```text
Delivered: provable-delivery skill draft + handback template (NIN-892)
Verdict: content complete for review / Formal: no CP bundle run for
  this docs PR; proof level L0 until the PR/commit anchor below
Evidence: this PR (anchor = PR URL + head commit, recorded in the
  PR body at creation; a hash inside the repo cannot anchor itself)
Key numbers: structural tests pass; full test suite result in PR body
Deviations: CP-A..CP-D checkpoint bundle not run for this small
  docs task (disclosed, not repainted PASS); anchor is the PR,
  i.e. L1 once opened, not L2
Not checked / limits: persona not approved; skill not yet used on
  3 real deliveries; auditctl checkpoint wiring depends on A4b;
  anchor enforcement depends on A8-L1
Next action needed from you: 陳皮 approve/amend persona adoption
```

That demo is deliberately honest about its own gaps: it shows the
format, and its deviation line is the point.

## Pending

- [ ] 陳皮 approves persona adoption (or amends rules).
- [ ] A4b checkpoint entry point lands; skill references updated
      to the exact commands.
- [ ] Next 3 real deliveries in handback format with bundle +
      anchor; deviation rate and silent-skip rate recorded per
      the skill's adoption-tracking section (target: zero silent
      skips).

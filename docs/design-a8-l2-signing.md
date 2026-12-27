# A8-L2 design: trusted timestamp + author/reviewer signatures (NIN-894, updated NIN-902)

Status: **design only — not implemented.** Key custody is now
decided (NIN-902: 陳皮 confirmed the 飛比同學 recommendation via
NIN-898, adopting the "option 4 variant" in §4 below). No code,
no new external service, and **no real key material** may be
introduced until implementation is separately confirmed by
陳皮. This update only closes design gaps; it generates no
keys and authorises no implementation.

Parent: NIN-876; follow-up: NIN-902. Depends on A8-L1
(NIN-878, external anchor).
Proof levels: L0 internal consistency only; L1 bundle hash
anchored outside the pack; **L2 = L1 + trusted timestamp +
author signature + reviewer countersignature**, verified by an
independent validator path. Anything missing degrades the
claimed level explicitly (§8), never silently.

## 1. Threat model

Actors: author (runs the audit, writes the pack), reviewer
(checks checkpoints, distinct session — already enforced by
preflight), owner (陳皮, holds the root key, approves
gates/delivery), third-party verifier (later, possibly hostile
environment, only pack + public references).

What L1 already stops: silent post-anchor tampering with packed
files (bundle hash mismatch against the anchored value).

What L1 does not stop, and L2 must address:

1. **Backdating / pre-dating.** The author anchors a pack today
   but claims it was produced last week (or anchors a pack
   rewritten after seeing the review, claiming it is the
   original). A Linear comment timestamp helps but is only as
   trustworthy as that platform and the account.
2. **Authorship repudiation / impersonation.** Nothing in the
   pack proves *who* produced it. Anyone with repo/comment
   access can anchor a pack under the audit's name.
3. **Reviewer absence.** Checkpoint entries name a reviewer
   session hash, but the reviewer never cryptographically
   attests "I reviewed this exact bundle". The author can write
   a plausible reviewer session id into an unanchored draft and
   anchor the result; L1 then freezes the forgery.
4. **Gate-advance forgery.** Ledger advance currently relies on
   hash-chain consistency inside the pack. The author can
   regenerate a whole self-consistent chain (that is exactly the
   L0 weakness, one level up) unless advancing a gate requires a
   signature the author does not hold.
5. **Key compromise / loss** (new risk L2 introduces): a stolen
   author key forges future packs; a lost reviewer key blocks
   gate advance. Custody, rotation and revocation are designed
   in §4 and §7, not improvised.
6. **Verifier capture.** If the same code that writes bundles is
   the only code that verifies them, a bug (or backdoor) in the
   writer is invisible. Verification needs an independent path.
7. **Replay / context confusion** (added NIN-902): a genuine
   signature lifted from one pack/gate/repo/environment and
   presented in another, where it was never intended to attest.
   Closed by canonical, context-bound envelopes (§5).
8. **Stale or forged trust data** (added NIN-902): verifying
   against an old key registry that predates a revocation, or a
   registry/revocation statement whose own authenticity or
   effective time is merely asserted. Closed by root-signed,
   sequenced registry + revocation statements (§6, §7).
9. **Tool substitution** (added NIN-902): the signing/TSA
   binaries themselves are swapped or silently upgraded, so
   "verified" means whatever the substituted tool says. Closed
   by pinned tool versions + hashes (§9).

Out of scope: proving the audit's *conclusions* are correct,
proving the target repo state beyond its recorded commit,
defending against an owner who signs in bad faith, and proving
a human (rather than a key holder) acted — see honest-claims
wording in §11.

## 2. Trusted timestamp: RFC 3161 vs Sigstore/Rekor

| | RFC 3161 TSA | Sigstore Rekor (transparency log) |
|---|---|---|
| What you get | Signed timestamp token over the bundle hash from a Time-Stamping Authority | Append-only log entry (inclusion proof + signed checkpoint) over a signed artifact/hash |
| Trust root | TSA certificate chain (public CAs offer free/paid TSAs) | Sigstore root; log operated by Sigstore project (public instance) or self-hosted |
| Identity binding | None by itself — proves *when*, not *who* | Strong: Fulcio short-lived certs bind signature to an OIDC identity |
| Offline verification | Yes: token + CA chain verify offline | Inclusion proof verifies offline against a signed checkpoint; checkpoint freshness needs periodic fetch |
| Operational cost | One HTTPS POST per anchor; stdlib cannot parse ASN.1/CMS properly — needs a vetted parser or external tool (`openssl ts`) | Needs cosign/rekor-cli or Sigstore libraries; heavier toolchain, network identity flow |
| Privacy | Hash only leaves the machine | Hash + signer identity go to a **public** log (public instance) — reveals audit cadence/identity metadata |
| Longevity | Token verifiable as long as CA chain + algorithms hold; re-timestamp before expiry | Log is append-only and witnessed; entries persist |

Recommendation (unchanged): **RFC 3161 first**, for the reasons
above — offline-verifiable, hash-only disclosure, no public
metadata leak, no identity-provider dependency. Which TSA
operator(s), free vs paid, and chain pinning remain owner
decisions (§12). §8 defines what happens when the TSA is
unreachable; a single TSA must not become a silent single
point of failure or of trust.

Rekor remains the upgrade path if public transparency becomes
a requirement, and is one candidate for the independent second
witness in the §8 downgrade path. The receipt schema (§10)
must leave room for a second timestamp witness.

Not recommended: git commit timestamps or Linear comment
timestamps as the L2 time source — platform/account assertions,
which is precisely the L1 limit. (They may still serve as the
L1-level second witness in §8, labelled as such.)

## 3. Signatures: minisign vs Sigstore (cosign)

| | minisign | Sigstore cosign (keyless) |
|---|---|---|
| Key model | Long-lived Ed25519 keypair, owner-generated | Ephemeral key + Fulcio cert from OIDC login |
| Custody burden | Real: private key must be stored, backed up, rotated | Minimal: identity provider account is the credential |
| Offline sign/verify | Fully offline; tiny format, easy independent verifier | Signing needs network + browser OIDC flow; verify offline with bundle |
| Identity meaning | "Holder of this key" — binding key→person is a social/owner attestation recorded once | "Holder of this OIDC account at signing time" |
| Fit for agents | Author/reviewer agents can hold scoped keys in their own environments | Agent OIDC identity is awkward; likely forces a human into every signing |
| Failure mode | Key loss/compromise (§1.5) | IdP/account compromise; public log metadata |

Recommendation (unchanged): **minisign** for author and reviewer
signatures, with the key→role/environment binding recorded in
the root-signed key registry (§6). A signature means "the
holder of this registered key signed these exact canonical
bytes" — nothing more (§11).

## 4. Key custody — DECIDED: option 4 variant (NIN-902)

陳皮 confirmed (via NIN-898) the following arrangement. Note
this is a **variant**, not the original NIN-894 §4 "option 4"
verbatim (that had the reviewer key owner-held); the original
options 1–4 are superseded by this section and kept only in git
history.

- **Author agent key**: held only in the author environment.
  Signs author-pack envelopes (§5) for packs produced there.
- **Reviewer agent key**: held only in the reviewer
  environment, a different environment from the author key.
  Signs reviewer-gate envelopes **per gate** (each CP gate
  advance needs its own reviewer signature over that gate's
  context — final-bundle-only countersigning is not sufficient
  under this decision).
- **Owner root key**: held by 陳皮 personally, offline except
  when signing. It signs **only** three things:
  1. the key registry (§6),
  2. revocation statements (§7),
  3. override statements (§4.1).
  It never signs packs or gates; a root signature on a pack or
  gate envelope is invalid by construction (wrong purpose, §5).
- **Per-environment separation**: each key is bound in the
  registry to exactly one role (`author` | `reviewer`) and one
  environment id. A key must not be copied to another
  environment; a new environment gets a new key and a new
  registry entry. Author and reviewer keys for the same audit
  must be different keys in different environments (validator
  enforces key_id and environment_id inequality, mirroring the
  existing distinct-session rule).
- **Key ids** are structured and never reused:
  `<role>-<environment>-<serial>` (serial monotonic per
  role+environment). Retired/revoked ids stay in the registry
  forever (§6, §10) so old signatures remain interpretable.
- **Rotation**: routine rotation = generate new key in the
  environment, root-sign a new registry version adding it with
  `valid_from`, overlap window where both verify, then
  end-date the old entry (`valid_until`, status `retired` —
  distinct from `revoked`, §7). Rotation cadence and passphrase
  / backup policy for agent keys are implementation-time owner
  decisions (§12); the root key's backup/escrow is 陳皮's
  decision alone and must be settled before any real key
  exists.
- **Compromise of an agent environment** = compromise of that
  role+environment key until revoked (§7). It does not
  compromise the other role, other environments, or the root.

### 4.1 Override

Gate advance hard-requires a reviewer signature, with exactly
one escape hatch: a **root-signed override** for a named gate
when the reviewer key is unavailable. An override envelope
(§5, purpose `override`) binds repo, issue, gate, checkpoint
hash, reason, and expiry (single-use, short-lived), and is
recorded in the pack as a deviation. An override is **not** a
reviewer signature and must never be presented as one: the
validator reports the level as `L2 (override)` at best, with
the reason, and report wording must disclose it (§11). Every
override is anchored with the pack (L1) so the audit trail
cannot quietly drop it. Overrides are exceptional; repeated
overrides indicate a custody problem to fix, not a workflow.

## 5. Canonical signing definition + context binding

Signatures are never over a bare hash or ad-hoc string. Every
signature is over a **canonical envelope**: a structured
document whose exact bytes are defined here, so writer and
independent validator (§10) cannot disagree about what was
signed.

### 5.1 Canonical bytes

- Envelope is a JSON object restricted to: strings, integers,
  booleans, null, arrays, and nested objects. **No floats**
  (timestamps are integer Unix seconds; hashes are lowercase
  hex strings). No duplicate keys.
- Canonicalisation: keys sorted by Unicode code point, no
  insignificant whitespace, strings as UTF-8 with minimal JSON
  escaping (`\"`, `\\`, and `\u00XX` for control characters
  only; no `\uXXXX` escaping of printable characters), integers
  in plain decimal with no leading zeros. (This is a strict
  subset profile in the spirit of RFC 8785 JCS; the
  implementation issue must either adopt RFC 8785 exactly or
  publish test vectors pinning this profile — vectors are part
  of the deliverable either way.)
- **Domain separation**: the signed bytes are
  `audit-a8-l2/v1\n<purpose>\n<canonical-json>`, where
  `<purpose>` is one of `author-pack`, `reviewer-gate`,
  `registry`, `revocation`, `override`. A signature made for
  one purpose can therefore never verify as another.
- **Hash-then-sign**: the signer signs the domain-separated
  canonical bytes with minisign; the pack records
  `envelope_sha256` = SHA-256 of those exact bytes. The TSA
  token (§8) is over `envelope_sha256` (for author-pack) so
  time, content and signer are bound together. Minisign's
  trusted comment, if present, is **not** trusted input:
  validators must ignore it for all security decisions.
- **Excluded from the envelope**: anything not listed in §5.2 —
  in particular file paths on the signer's machine, free-text
  comments, and the signature itself. If it is not in the
  envelope, the signature does not attest to it (§11).

### 5.2 Envelope fields (context binding / anti-replay)

Common fields, all mandatory unless marked:

| Field | Meaning |
|---|---|
| `schema` | `a8-l2-envelope/1` |
| `purpose` | as §5.1 |
| `repo_id` | canonical repo identifier (e.g. `github.com/NineAIGroup/audit-repo-unittest`), from registry/config, not from the pack's own claim |
| `issue_id` | e.g. `NIN-902` |
| `gate_id` | `CP-A`…`CP-D` for `reviewer-gate`/`override`; null otherwise |
| `bundle_sha256` | canonical manifest/bundle hash (same hash as L1) |
| `ledger_head_sha256` | hash-chain head at signing time |
| `checkpoint_sha256` | gate entry hash (`reviewer-gate`/`override`; null otherwise) |
| `environment_id` | signer's registered environment |
| `key_id`, `role` | signer identity as in registry |
| `registry_sequence` | registry version the signer believed current (§6) |
| `sequence` | monotonic per (key_id, purpose): each signature increments; gaps/duplicates are flagged |
| `nonce` | ≥128-bit random, hex; makes each envelope unique even if all else repeats |
| `issued_at_claimed` | signer-claimed Unix seconds — a claim, not proof (§7, §11) |
| `expires_at` | mandatory for `override`; null for pack/gate signatures (they attest to a historical fact, they do not expire) |

Purpose-specific fields: `registry` envelopes embed the full
registry document (§6); `revocation` envelopes embed the
revocation statement (§7); `override` adds `reason`.

Anti-replay rules the validator must enforce:

- A signature verifies **only** for the exact context in its
  envelope. Replaying a reviewer-gate signature onto another
  gate, issue, repo, bundle, ledger head, or environment fails
  because those fields will not match the presented context.
- `role`/`key_id`/`environment_id` must match a registry entry
  authorised for that purpose (root key: registry/revocation/
  override only; reviewer key: reviewer-gate only; author key:
  author-pack only). Cross-role use fails even if the
  cryptography verifies.
- Duplicate presentation of the *identical* envelope in its
  *identical* context is the same attestation (idempotent),
  not a second attestation; `sequence` + `nonce` let the
  validator detect a signer issuing two different envelopes
  with one sequence number (equivocation — flag for owner
  judgement, do not silently accept either).
- `issued_at_claimed` never establishes ordering or
  pre-revocation status by itself; only TSA time does (§7).

## 6. Key registry: who signs, freshness, distribution

- The registry is a canonical document (same profile as §5.1,
  purpose `registry`) **signed by the owner root key only**.
  An unsigned or agent-signed registry is invalid. Entries map
  `key_id` → {role, environment_id, holder description, public
  key, valid_from, valid_until, status:
  `active|retired|revoked`}. The root public key itself is
  identified by fingerprint recorded out-of-band (owner
  channel) and in-repo; validators pin that fingerprint — a
  registry that introduces a new root is invalid by definition.
- Registry header: `sequence` (monotonic integer, increments
  every version, never reused), `issued_at` (root-claimed),
  `next_update_by` (freshness deadline), `supersedes_sha256`
  (hash of previous registry version, forming a chain).
- **Freshness**: a registry is *fresh* until `next_update_by`
  (proposed default: issued + 30 days; exact window is an owner
  decision, §12). Rules:
  - **New gate advance / new signing**: requires a fresh
    registry. Stale registry → fail closed (do not sign, do not
    advance) until a fresh root-signed registry is obtained.
    Signing against a registry that may predate a revocation is
    exactly the §1.8 failure.
  - **Historical verification**: uses the registry snapshot
    archived with the pack (§10) plus any later revocation
    statements; freshness is judged relative to the signature's
    trusted time, not to today. An old pack does not become
    unverifiable merely because the registry has since moved on.
  - Sequence regression (presented registry sequence lower than
    one already seen for the same root) → reject and flag;
    equal sequence with different hash → equivocation, flag.
- **Distribution**: current registry lives in-repo (changes via
  PR, but the root signature — not the PR — is the authority);
  every pack archives the exact registry version it was signed
  under (§10). Fetching a newer registry is a read of a signed
  document, never trust in the transport.

## 7. Revocation and trustworthy effective time

- Revocation is a canonical statement (purpose `revocation`)
  **signed by the root key**, containing: `key_id`,
  `reason` (`compromise|loss|retirement-dispute|other`),
  `compromised_from_claimed` (earliest time compromise is
  believed possible; may be null if unknown),
  `effective_at` (from when signatures must fail),
  `registry_sequence` (the registry version that will carry
  status `revoked`), and its own monotonic revocation sequence.
- **Effective time must itself be trustworthy**: the revocation
  statement's `envelope_sha256` gets an RFC 3161 timestamp
  (dual TSA where available, §8) at publication. Without that,
  a revocation could be backdated to invalidate inconvenient
  genuine signatures, or postdated to protect forged ones.
  `effective_at` earlier than the TSA-proven publication time
  is treated as a *claim* requiring owner judgement, not as
  established fact.
- Validator rules for a signature by a revoked key, using the
  signature's **trusted (TSA) time** `t_sig`:
  - `t_sig` ≥ `effective_at` → **fail**.
  - `compromised_from_claimed` ≤ `t_sig` < `effective_at` →
    **indeterminate**: cryptographically valid, trust unknown;
    report as such for owner judgement, never auto-pass.
  - `t_sig` < `compromised_from_claimed` (and
    `compromised_from_claimed` is set) → valid, flagged
    "pre-compromise-window".
  - No trusted time on the signature (claimed time only) →
    cannot establish pre-revocation status → indeterminate at
    best. This is a concrete reason L2 requires the timestamp.
- Revocation does not rewrite history: packs signed before the
  compromise window keep their level with the flag above;
  nothing is silently upgraded or downgraded in old reports —
  re-verification produces a new verdict with reasons.
- Root-key compromise is catastrophic and out of scope for
  in-band recovery: it requires out-of-band root replacement
  and re-issuing the registry; the design must say so plainly
  (§11) rather than pretend a procedure fixes it.

## 8. Timestamping and TSA-unreachable downgrade

- Normal path: **dual TSA** — request RFC 3161 tokens from two
  independent TSA operators over the author-pack
  `envelope_sha256` (and over revocation/registry hashes where
  §6–§7 require). One valid token from a pinned, registry-listed
  TSA chain suffices for the time claim; the second is
  redundancy against outage and against one operator's failure.
  Both tokens, when obtained, are archived (§10). TSA chains
  are pinned in the registry (operator, chain fingerprint,
  policy OID); a token from an unpinned TSA does not count.
- If **both** TSAs are unreachable (or return invalid tokens):
  - The pack may still be anchored at **L1**, retaining an
    independent **second witness** where available (e.g. a
    Rekor entry, or a second external anchor on an independent
    platform) — labelled as L1 evidence, not time proof.
  - Claimed level is **L1 (timestamp unavailable)** with an
    explicit `timestamp_status: unavailable-downgraded` marker
    in the receipt, the reason, and the attempts made. It must
    never be reported as L2, and templates must not render the
    L2 line.
  - **Retry/backfill**: obtaining a TSA token later proves the
    envelope existed **by the backfill time only**. A backfilled
    token is stored as `timestamp_backfilled_at` and does not
    retroactively prove the original claimed time; the level
    becomes `L2 (backfilled timestamp)` only if owner policy
    accepts existence-by-backfill-time for that audit, otherwise
    it stays L1. Silent backfill-and-claim-L2 is forbidden.
  - Gate advance under downgrade: reviewer signatures still
    required (§4); only the time claim degrades. Whether gates
    may advance at all without TSA time is an owner policy
    decision (§12) — default proposed: advance allowed,
    level honestly labelled, backfill attempted within a
    defined window.

## 9. External binary pinning

Signing/verification depends on external binaries (`minisign`,
`openssl` for RFC 3161, any TSA client). Unpinned tools make
"verified" meaningless (§1.9).

- A **tool manifest** (in-repo, covered by the registry's
  authority or root-signed alongside it) pins each tool:
  name, exact version, source (URL/distribution), SHA-256 of
  the binary or release archive per platform, and the
  invocation profile (flags) the design assumes.
- Before any sign/verify operation, the tool's hash is checked
  against the manifest; mismatch → **fail closed**, no fallback
  to whatever is on `PATH`. Tool name + version + hash actually
  used are recorded in the receipt.
- Upgrades are deliberate PRs: bump manifest, re-run the full
  negative-vector suite (§10) plus interoperability vectors
  (old signatures verify under new tool; new signatures verify
  under previous tool during transition), and note the change
  in claim–evidence. No silent auto-upgrade.
- If a pure-Python verifier is ever vendored instead (§10), it
  is pinned the same way (source hash + test vectors), and the
  binary-pinning rule applies to whatever remains external.

## 10. Independent validator + long-term verification

The verifier must not share fate with the writer:

- Separate module (`scripts/verify_l2.py`, new) implementing,
  from the specs rather than by importing writer code:
  manifest/bundle-hash recomputation, ledger hash-chain and
  gate-order checks, canonical-envelope reconstruction (§5)
  byte-for-byte, minisign signature verification (Ed25519 via a
  vetted path — Python stdlib has no Ed25519 verify; options:
  shell out to pinned `minisign -V` per §9, or vendor a small
  audited pure-Python verifier with test vectors), RFC 3161
  token verification (pinned `openssl ts -verify` or a vetted
  ASN.1 parser; TSA chains pinned per §8), registry chain +
  freshness + revocation rules (§6–§7).
- Negative-test vectors are part of the deliverable, each must
  fail with a named reason: tampered file; swapped signature;
  reviewer==author key or environment; expired/retired/revoked
  key (each §7 time case); timestamp over a different hash;
  gate PASS without reviewer signature; reordered ledger;
  **replayed envelope** (other gate/issue/repo/environment);
  wrong-purpose signature (root signing a gate, author signing
  a registry); non-canonical envelope bytes; stale registry at
  signing; registry sequence regression/equivocation;
  backdated revocation without TSA proof; TSA token from
  unpinned chain; downgraded pack claiming L2; tool-hash
  mismatch (§9).
- The validator prints the proof level it can actually
  establish (L0/L1/L1-downgraded/L2/L2-override/L2-backfilled)
  and why anything higher failed; report templates carry the
  level line (NIN-878).
- Receipt schema extension is additive (`anchor-receipt/2.0`
  fields optional), so L1 packs keep verifying as L1.

**Long-term preservation** — a pack must remain verifiable
years later, after keys rotate and certs expire. Each L2 pack
archives, alongside the bundle:

- the exact canonical envelopes + signatures, and
  `envelope_sha256` values;
- the registry version signed under, plus the registry chain
  back to genesis (or a root-signed checkpoint of it), and the
  root public-key fingerprint;
- all revocation statements known at pack time (later ones are
  fetched/applied at re-verification, §7);
- TSA tokens **and** the full TSA certificate chain + revocation
  status evidence (CRL/OCSP snapshot) as of timestamping, so
  expiry later does not void verification;
- the tool manifest version used (§9) and algorithm identifiers
  for every hash/signature, so future algorithm weakness is
  assessable;
- **re-timestamping**: before a TSA chain or algorithm is
  expected to weaken/expire, archive evidence is re-timestamped
  (new token over the previous evidence hash, in the spirit of
  RFC 4998 evidence records), preserving the original bytes.
  Schedule/retention period is an owner decision (§12); the
  mechanism must exist in the design now because it cannot be
  retrofitted after expiry.
- Format migration, if ever needed, preserves original bytes +
  hashes and adds a migration attestation; it never rewrites
  the original evidence.

## 11. Honest claims — 講法唔過頭

What L2 **does** establish, when the validator passes:

- "This exact bundle (hash …) was signed by the holder of
  registered author key X (environment E) and countersigned
  per gate by the holder of registered reviewer key Y
  (environment F), and the author envelope existed by TSA time
  T (operator O). The registry binding X/Y to those roles was
  signed by the owner root key (registry sequence N)."

What L2 does **not** establish, and reports must never imply:

- That a named **human** personally acted — keys are held by
  agents/environments; the registry binding is an owner
  attestation, not identity proof.
- That the audit's **conclusions are correct**, that tests were
  adequate, or that the target repo state is anything beyond
  its recorded commit.
- That a key was **not compromised** at signing time — only
  that no revocation covering that time is known (§7
  indeterminate cases stay indeterminate).
- That `issued_at_claimed` is true — only TSA time is proven,
  and backfilled time proves existence-by-then only (§8).
- That a downgraded/override/backfilled pack is plain "L2" —
  the qualifier is part of the claim and must appear wherever
  the level appears.
- Anything about content **outside** the signed envelope (§5.1).

Approved short wording: "L2: author+reviewer signed, TSA time
T" (with qualifiers as applicable). Forbidden wording:
"proven correct", "guaranteed untampered since creation"
(only since anchoring/timestamping), "reviewed by 陳皮"
(unless 陳皮 personally signed, which the root key never does
for gates), "non-repudiable" without the key-holder qualifier.

## 12. Remaining open questions for the owner （陳皮）

Custody (§4) and per-gate reviewer signing are decided.
Still to decide before/at implementation:

1. TSA operator(s) for dual timestamping (§8): which two,
   free vs paid, hash-only disclosure acceptable? Second
   witness choice for the downgrade path (Rekor vs second
   anchor)?
2. Registry freshness window (§6; proposed 30 days) and
   gate-advance policy when TSA is down (§8).
3. Root-key backup/escrow + passphrase/hardware policy; agent
   key passphrase, backup and rotation cadence (§4).
4. Canonicalisation: adopt RFC 8785 exactly, or the §5.1
   profile with published vectors?
5. Tooling: pinned `minisign`/`openssl` binaries (§9) vs
   vendored pure-Python verification (§10) — and who maintains
   the tool manifest?
6. Retention period + re-timestamping schedule (§10).
7. Override policy details (§4.1): max frequency / expiry
   window before it is treated as a custody failure.

## 13. Non-goals until implementation is confirmed

No implementation, **no key generation (real or "temporary")**,
no TSA/Rekor account or network call, no schema change in
shipped code. This NIN-902 update is design text only. On
陳皮's separate implementation confirmation, work splits into
small issues (canonical envelope + author signing; reviewer
per-gate countersign + gate-advance rule; registry/revocation
tooling; dual-TSA client + downgrade path; tool manifest;
independent validator + negative vectors; archival/
re-timestamping), each with claim–evidence, independent PR and
米米同學 review, stopping at ReadyForReview — never self-Done.

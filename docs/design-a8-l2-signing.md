# A8-L2 design: trusted timestamp + author/reviewer signatures (NIN-894)

Status: **design only — not approved, not implemented.** No code,
no new external service, and no key material may be introduced
until this design is approved by the owner (陳皮) via 米米同學.
Key custody in particular is an owner decision; this document
lays out options and a recommendation, it does not decide.

Parent: NIN-876. Depends on A8-L1 (NIN-878, external anchor).
Proof levels: L0 internal consistency only; L1 bundle hash
anchored outside the pack; **L2 = L1 + trusted timestamp +
author signature + reviewer countersignature**, verified by an
independent validator path.

## 1. Threat model

Actors: author (runs the audit, writes the pack), reviewer
(checks checkpoints, distinct session — already enforced by
preflight), owner (陳皮, approves gates/delivery), third-party
verifier (later, possibly hostile environment, only pack +
public references).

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
   gate advance. Custody and rotation must be designed, not
   improvised.
6. **Verifier capture.** If the same code that writes bundles is
   the only code that verifies them, a bug (or backdoor) in the
   writer is invisible. Verification needs an independent path.

Out of scope: proving the audit's *conclusions* are correct,
proving the target repo state beyond its recorded commit, and
defending against an owner who signs in bad faith.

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

Recommendation (for owner approval): **RFC 3161 first.**
Rationale: the missing L2 property is chiefly *when* plus
*whose signature* (§3 covers who with local keys). RFC 3161
gives an offline-verifiable timestamp with hash-only disclosure,
no public metadata leak, and no identity-provider dependency —
matching this toolkit's stdlib-only, no-network-by-default
posture. The TSA choice (which operator, free vs paid, chain
pinning) is an owner decision (§6).

Rekor remains the upgrade path if public transparency
("anyone can see this audit existed at time T, and the log
cannot be quietly forked") becomes a requirement; its cost is
public metadata and a heavier toolchain. Designing the receipt
schema (§5) so a Rekor entry can be added later as a second
timestamp witness is cheap now.

Not recommended: relying on git commit timestamps or Linear
comment timestamps as the L2 time source — both are
platform/account assertions, which is precisely the L1 limit.

## 3. Signatures: minisign vs Sigstore (cosign)

| | minisign | Sigstore cosign (keyless) |
|---|---|---|
| Key model | Long-lived Ed25519 keypair, owner-generated | Ephemeral key + Fulcio cert from OIDC login |
| Custody burden | Real: private key must be stored, backed up, rotated | Minimal: identity provider account is the credential |
| Offline sign/verify | Fully offline; tiny format, easy independent verifier | Signing needs network + browser OIDC flow; verify offline with bundle |
| Identity meaning | "Holder of this key" — binding key→person is a social/owner attestation recorded once | "Holder of this OIDC account at signing time" |
| Fit for agents | Author/reviewer agents can hold scoped keys in their own environments | Agent OIDC identity is awkward; likely forces a human into every signing |
| Failure mode | Key loss/compromise (§1.5) | IdP/account compromise; public log metadata |

Recommendation: **minisign** for author and reviewer
signatures. Audits here are produced and reviewed by agents
under owner direction; long-lived scoped keys fit that, verify
offline, and the format is small enough for a genuinely
independent validator implementation (§5). The key→person
binding is recorded once in a signed-by-owner key registry
(§4), which is honest about what the signature means.

## 4. Who signs what; gate advance

- **Author signature**: over the bundle hash (same canonical
  manifest hash as L1) at pack time. Receipt gains
  `author_signature` {key_id, signature, signed_at_claimed}.
- **Reviewer countersignature**: over the checkpoint bundle hash
  at each gate (CP-A…CP-D) or, minimally, over the final bundle
  hash + gate verdicts. Reviewer key must differ from author
  key (enforced by key_id, mirroring the session rule).
- **Gate advance requires reviewer signature**: `advance`
  refuses to move a gate to PASS without a valid reviewer
  countersignature over that gate's entry hash. This closes
  threat §1.4: the author alone cannot manufacture a passed
  gate, even with a fully self-consistent ledger.
- **Timestamp**: RFC 3161 token over (bundle hash + author
  signature), obtained at anchor time; token stored in receipt.
  L2 requires all three: external anchor (L1) + valid timestamp
  token + author & reviewer signatures from registered keys.
  Anything missing degrades the claimed level honestly (L1 or
  L0), never silently.
- **Key registry**: a small file (in-repo, owner-approved
  changes only via PR) mapping key_id → {role: author|reviewer,
  holder, public key, valid_from, valid_until, status}. The
  validator trusts only registry keys; rotation = new entry +
  old entry end-dated, old signatures remain verifiable.
- **Revocation**: registry status `revoked` with effective
  time; signatures after that time fail, earlier ones are
  flagged for owner judgement (timestamp token decides "earlier"
  objectively — another reason to have it).

### Key custody — OWNER DECISION REQUIRED

Options, no default assumed:

1. **Owner-held keys, agents request signatures** — strongest
   control; owner becomes a bottleneck for every gate.
2. **Per-agent keys in each agent's environment** (author key
   with the author agent, reviewer key with the reviewer
   agent), owner holds the registry + a revocation path.
   Matches current working pattern; compromise of an agent
   environment = compromise of that role's key until revoked.
3. **Hardware-backed** (e.g. minisign key on a hardware token /
   age-plugin) — strongest custody, worst agent ergonomics.
4. **Split**: author key per-agent (option 2), reviewer key
   owner-held (option 1) — gate advance stays a human act.

Also to decide: backup/escrow of private keys, passphrase
policy, rotation cadence, and what happens to in-flight audits
on revocation. **Implementation must not start until custody is
decided**; generating keys "temporarily" would create exactly
the unowned-key risk this design exists to avoid.

## 5. Independent validator plan

The verifier must not share fate with the writer:

- Separate module (`scripts/verify_l2.py`, new) implementing,
  from the specs rather than by importing writer code:
  manifest/bundle-hash recomputation, ledger hash-chain and
  gate-order checks, minisign signature verification (Ed25519
  via a vetted stdlib-adjacent path — note: Python stdlib has no
  Ed25519 verify; options: shell out to `minisign -V`, or vendor
  a small audited pure-Python verifier with test vectors),
  RFC 3161 token verification (via `openssl ts -verify` or a
  vetted ASN.1 parser; pin the TSA chain in the registry).
- Negative-test vectors are part of the deliverable: tampered
  file, swapped signature, reviewer==author key, expired/revoked
  key, timestamp over a different hash, gate PASS without
  reviewer signature, reordered ledger — each must fail with a
  named reason.
- The validator prints the proof level it can actually
  establish (L0/L1/L2) and why anything higher failed; report
  templates already carry the level line (NIN-878).
- Receipt schema extension is additive (`anchor-receipt/2.0`
  fields optional), so L1 packs keep verifying as L1.

## 6. Open questions for the owner （陳皮）

1. Key custody: option 1/2/3/4 in §4? Backup and passphrase
   policy?
2. Timestamp: RFC 3161 accepted? Which TSA operator (free
   public TSA vs paid), and is hash-only disclosure to that TSA
   acceptable? Or is Rekor/public transparency wanted despite
   metadata disclosure?
3. Reviewer countersignature per gate, or final-bundle only?
   (Per-gate is stronger; more signing operations.)
4. Does gate advance *hard-require* the reviewer signature
   (fail-closed, possible deadlock if reviewer key is lost), or
   allow an owner-signed override recorded as a deviation?
5. Key registry location and change process (in-repo PR with
   owner approval assumed — confirm).
6. Signature tooling: shell out to `minisign`/`openssl`
   binaries (new runtime dependency) vs vendored pure-Python
   verification (more code to audit)?
7. Retention: re-timestamping schedule before TSA cert/algorithm
   expiry for long-lived packs?

## 7. Non-goals until approved

No implementation, no key generation, no TSA/Rekor account or
network call, no schema change in shipped code. On approval,
implementation splits into small issues (receipt schema +
author signing; reviewer countersign + gate-advance rule;
timestamp client; independent validator + negative vectors),
each with claim–evidence as usual.

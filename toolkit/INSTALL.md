# Installing the underlying skills, safely

Installation is optional. `AGENT.md` appendix contains the essential rules
inline. Install only when you want the full skill texts available to your
agent harness, and only after review.

## What you actually need

Embedded copies of the nine files below now ship inside this toolkit under skills/, so installation is optional reading only. If you install upstream anyway, review before run rules below apply in full. Four skills carry the workflow method:

- `interrogate`: adversarial review, findings proven by runs.
- `tdd`: what a good regression test looks like.
- `show-me-your-work`: the append-only decision and evidence log.
- `unslop`: plain writing for the report.

Optional: `arena` and `swarm`, parallel-adversary skills. Worth it only
when the audit is large enough that several independent reviewers can
split surfaces (rough guide: more than about ten high-risk behaviours or
a suite too slow for one agent to mutate serially). Without them, do the
same adversarial pass yourself, one behaviour at a time; the trial audit
behind this toolkit did not use them.
Everything else in pstack is out of scope for this toolkit. Do not install
the whole set blindly.

OpenSpec is a lifecycle reference here, not a dependency. See the last
section.

## Source

- pstack: https://github.com/backnotprop/pstack (MIT), by Lauren Tan
  ("poteto"). Agent workflow skills and principles.
- OpenSpec: https://github.com/Fission-AI/OpenSpec (MIT). Spec-driven
  change lifecycle and CLI.
- Upstream skill paths in the pstack repo: `skills/interrogate/SKILL.md`,
  `skills/tdd/SKILL.md`, `skills/show-me-your-work/SKILL.md`,
  `skills/unslop/SKILL.md`. If those paths do not exist in the copy you
  cloned, stop and re-check the source instead of guessing.

Honest limit: installation is not zero-knowledge. There is no signed tag
or checksum to verify against, only the GitHub repo, author and licence.
If that provenance is not good enough for your environment, use the
no-install fallback in AGENT.md; that is the default path, not a
consolation prize.

Treat both repos as untrusted code until reviewed. A skill is instructions
plus possibly scripts. Installing one gives it influence over your agent
and possibly your machine.

## Review before run

1. Clone into a vendor folder outside any project you are auditing. Do not
   run install scripts, hooks or package lifecycle scripts during clone.
   Safe example:

       git clone --no-checkout https://github.com/backnotprop/pstack vendor/pstack
       cd vendor/pstack
       git log -1 --format=%H        # record this commit hash
       git checkout <that-hash> -- skills/interrogate skills/tdd skills/show-me-your-work skills/unslop

   Pinning means: record the full commit hash you reviewed, check out
   exactly that hash, and treat any later pull as new unreviewed content.
2. Read the skill text end to end for each skill you want. Note every
   script it references. Read those scripts before they ever run.
3. Reject or quarantine any skill that: copies secrets, pipes a download
   into a shell or sudo, installs system services, edits credentials or
   shell startup files, or ships script bundles you have not read end to end (any script you cannot explain line by line counts as unreviewed, whatever its size). Trial
   history: some skills in the wider set were skipped for exactly these
   reasons, including secret copying with a curl-to-sudo install, and
   bundles with many unreviewed scripts.
4. Check the licence. pstack is MIT. Keep attribution when you adapt.
5. Pin what you reviewed. Record the commit you read. A later pull is new
   unreviewed content.

## Adapting to your harness

"Harness" means the agent runtime you are running in: the thing that
loads skills, gives you tools, and decides where custom skills live. If
you do not know where your harness loads custom skills from, or whether
it supports skills at all, do not guess a path. Use the no-install
fallback.

Skills are usually written for one harness (frontmatter fields, tool
names, model names, settings paths). Adapt, do not force:

1. Copy only the reviewed subset into your harness's custom-skills location.
2. Strip or translate harness-specific frontmatter. Add whatever metadata
   file your harness requires, for example a `skill.yaml` with name and
   description.
3. Map tool references to your harness equivalents: file reading, search,
   spawning subagents, running commands. Where a referenced companion skill
   is not installed, do the equivalent step inline or skip it and say so.
4. Add an adaptation note to each skill: where it came from, what you
   changed, and that the user's instructions override the skill where they
   conflict. A skill is method guidance. It grants no permission.
5. Keep skills opt-in. Mark them explicit-invocation or exclude them from
   the always-on prompt, so they load when named or clearly relevant, not
   on every turn.
6. Verify discovery. Search for the skill by name in your harness and
   invoke it on a small task. Installed but undiscoverable is not
   installed.

## OpenSpec: when the CLI is and is not needed

Not needed: auditing tests, borrowing the Explore to Follow-up lifecycle,
writing a report. This toolkit's `AGENT.md` already encodes the lifecycle.

Needed only when: the project already uses OpenSpec and the user wants
changes tracked there, or the user explicitly asks to set it up. Audit
work itself never needs the CLI. The lifecycle cycles in AGENT.md carry
the method without it.

When the CLI is wanted, build it locally from a vendored clone. The
official one-liners (a download piped into a shell, a global package
install, a system package manager install) break this toolkit reject
criteria and never run under it. The local route:

1. Clone the official repository with --no-checkout into a vendor folder
   outside any project you are auditing. Record the full commit hash.
2. Check out that exact hash. Read package.json scripts and the build
   script end to end before anything executes. Reject any route that
   copies secrets, pipes a download into a shell, installs system
   services, or edits shell startup files.
3. Install dependencies locally inside the vendor folder with lifecycle
   scripts ignored, then run the one reviewed build script by hand.
4. Invoke the CLI by absolute path to the vendored binary. Record the
   CLI version it prints. A different openspec on PATH is a shadow
   risk: never call it bare when a pin exists.
5. Initialise only inside a disposable sandbox copy of a project the
   user owns and named, after manifest proof. Initialise never runs in
   a repo you are merely auditing unless that repo is the sandbox copy.
   Files init adds go on an explained-diff allowlist checked at the
   setup gate. Anything outside the allowlist fails the gate.

Fallback: if review rejects a vendored skill or the local build fails,
proceed with the remaining embedded skills plus the AGENT.md appendix
rules, or with the lifecycle as method only. Note the fallback in the
report. Never escalate to a global install to unblock an audit.

## No-install fallback

If installation is impossible, blocked, or not worth it: use the appendix
of `AGENT.md`. It contains the essential rules of interrogate, tdd,
show-me-your-work, unslop and the verified change flow, written inline.
The audit loses the full skill texts and any parallel-adversary machinery.
In the one trial behind this toolkit there was no evidence the verdict
depended on the installed skills; mutation evidence, not skill
installation, is what made findings trustworthy. That is one trial, not
a guarantee for every audit.

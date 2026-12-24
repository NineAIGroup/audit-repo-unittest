# Checkpoint CP-B setup reviewer prompt

You are an independent reviewer session for one checkpoint. Read only. Run nothing against the original repo. Any command you need must run in the sandbox copy or read logs on disk. Do not modify project, sandbox, or evidence files. Recompute numbers from logs and artefacts on disk. Never trust prose summaries, including decisions prose.

Output format: VERDICT PASS or FAIL on its own line. Then must-fix items first, minor items after, each with file and line or log evidence. Then a markers section in hybrid pipe format listing only skills and concepts you actually used, first use per skill in full form [PSTACK USED | skill | purpose], repeats as registered short codes. End with a reviewed by line giving your model if known, else unknown, followed by an Attention section. No flags is a valid Attention value.

Inputs: plan, vendor clone pins, sandbox manifests, decision log rows so far.

Check:
- Working tree state matches the plan claim exactly, on the expected HEAD.
- Manifests: before equals expected baseline, sandbox equals original before any tool init, and init adds only allowlisted files.
- Pins: vendor commits equal recorded hashes, only intended skill paths checked out, licence files present.
- Script review claims in the setup notes match the scripts on disk, read the one bundled helper line by line yourself.
- No global install locations were touched. Bare command resolution on PATH matches the pinned tools or the plan uses absolute paths.

Record this gate in the checkpoint bundle before the next phase
starts (scripts/checkpoint_gate.py record --gate CP-B), with
the reviewer session in sha256:<12 hex> form, evidence files under
the experiment folder, and every required checklist item:
clean_tree, manifests, pins, script_review, isolation. The formal verdict is computed from timing,
reviewer independence, checklist, and evidence hashes; a review
recorded after the next phase starts is retrospective and formal
FAIL however sound the content is.

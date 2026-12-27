# Anchor demo pack (NIN-878)

Proof level: L1 — bundle hash anchored in a Linear comment on
NIN-878; receipt in json/anchor-receipt.json.

This tiny pack exists so anyone can check the A8-L1 mechanism
end to end: run
`python3 scripts/anchor.py verify --pack examples/anchor-demo-pack`,
then change any byte in this file or json/raw.json and run it
again — verification must fail. Compare the receipt's
bundle_sha256 against the anchored Linear comment named in the
receipt.

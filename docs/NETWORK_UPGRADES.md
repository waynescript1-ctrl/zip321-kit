# Payment links across network upgrades

What the kit's parser does with addresses around NU6.3 (Ironwood) and the
upgrades proposed after it. Read from github.com/zcash/zips `main` on
2026-12-20; tests: [`tests/test_network_upgrades.py`](../tests/test_network_upgrades.py).

## NU6.3: Ironwood has no address of its own

- ZIP 316's typecode table still ends at `0x03` Orchard; `0x04..=0xBF` are
  unassigned. No Ironwood receiver, no new prefix.
- ZIP 326 (Draft), "Restrictions on sending": after NU6.3 "a wallet that sends
  funds to an external Orchard-protocol receiver, such as the Orchard receiver
  of a unified address, MUST send them to the *Ironwood pool*". ZIP 2006
  (Final) makes an Orchard-pool output to another party's receiver invalid.

So a ZIP 321 link written today to a UA with an Orchard receiver stays valid
after NU6.3, and the same link pays into Ironwood. The change is in the paying
wallet (which pool it builds the output in), not in the link. The kit parses
such links exactly as before (`test_orchard_receiver_links_parse_unchanged`,
mainnet and testnet, `u` and `zu`).

## A receiver type that does not exist yet

If a later upgrade assigns a new typecode, today's parser sees it as
`unknown-0x..`:

| link to a UA with | parser | why |
|---|---|---|
| Orchard (or Sapling) + a new typecode | accepted, the new item listed and ignored | ZIP 316: "Consumers MUST ignore constituent Items with Typecodes they do not recognise" |
| only a new typecode, Revision 0 (`u1…`) | refused, `INVALID_ADDRESS` | ZIP 316: a Revision 0 UA "MUST contain at least one shielded Item (currently Typecodes 0x02 and 0x03)" |
| only a new typecode, Revision 2 (`zu1…`) | accepted, but no receiver in it is one a current wallet can pay | Revision 2 drops the shielded-item rule |
| the same with `memo=` | refused, `MEMO_ON_TRANSPARENT` | the parser cannot know that the new type takes memos, so it allows a memo only with a Sapling or Orchard receiver |
| the same with `req-asset=` | refused, `ASSET_REQUIRES_ORCHARD` | ZIP 321: a Custom Asset request needs an Orchard receiver |

`web/zip321.js` gives the same verdicts (checked once with Node on 2026-12-20; the
Python tests above are what CI runs).

## NU8 proposal: Sapling as a source only

ZIP 219 (Draft) would make the Sapling pool balance non-increasing from NU8:
a Sapling output must be funded by Sapling spends in the same transaction, and
wallets "MUST NOT create transactions that contain one or more Sapling outputs
together with one or more inputs from outside the *Sapling pool*". A link to a
`zs1…` address, or to a UA whose only shielded receiver is Sapling, would then
be payable only by a wallet that still holds Sapling notes.

The kit keeps accepting Sapling recipients (`test_sapling_only_recipient_still_parses`):
the ZIP is a draft, NU8 has no activation height, and a link cannot say which
pool will pay it. It does not warn about them yet.

## Not done

- No wallet was run across an upgrade: what a wallet does at activation was
  not observed here, only what the link parser does with the addresses.
- No lint warning for Sapling-only recipients; it would be one line in
  `zip321/lint.py` and its ports once ZIP 219 is scheduled.
- No upstream test vectors exist for a new receiver typecode; the cases above
  are built with the kit's own `encode_unified`.

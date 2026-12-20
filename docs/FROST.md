# FROST co-signing: checking an authorization against a payment request

When a payment needs t of n signers (FROST), two questions come before and after the money moves:
did the group really sign, and did it sign *this* payment? `python -m zip321 frost-check` answers both
for a ZIP 321 request, with no Rust and no keys.

```
# treasurers signed the ZIP 321 link itself: the link is the request
python -m zip321 frost-check --group tests/data/frost/group.json --auth tests/data/frost/auth-12.json

# a payout that went out on testnet, its viewing-key row, and the chain (read-only)
python -m zip321 frost-check --group docs/runs/frost-ashyq-run6.json --auth docs/runs/frost-ashyq-run6.json \
    --export docs/runs/frost-ashyq-run6.json --live --explorer "https://api.testnet.cipherscan.app/api/tx/{txid}"

# a raw message, signature and randomizer as a FROST coordinator publishes them
python -m zip321 frost-check --group pkg.json --message-file msg.txt --signature <128 hex> --randomizer <64 hex> \
    --request "zcash:..."
```

Exit 0: no check failed (some may be WARN, not checkable). Exit 1: a check failed. Exit 2: bad input.

## What is checked

| Check | How |
|---|---|
| signature | RedPallas SpendAuth verification in pure Python: `[s]B == R + [c]rk`, `c = BLAKE2b-512("Zcash_RedPallasH", R ‖ rk ‖ msg)`; for re-randomized FROST `rk = vk + alpha·B` with the published randomizer. One share alone, a changed message, signature or randomizer, or another group: FAIL |
| signed request | if the signed message is a ZIP 321 URI: equal to the request byte for byte, or the same payments (address, amount, memo of each) written differently; any difference: FAIL naming the field |
| signed payout text | if the signed message is the `ashyq-qor payout authorization v1` text: its `amount_zat` and network against the request. Its recipient is a label, not an address: WARN, not hidden |
| payment row | amount (an outgoing viewing-key row is payment plus fee; up to 50 000 zat above is reported as the fee), memo byte for byte, `FROST:<id>` in the memo equal to sha256(signature)[:16], the address when the row has one (WARN when it does not) |
| on chain (`--live`) | lightwalletd `GetTransaction` gives the txid's height; `GetBlock` at that height lists the txid; both read-only |
| second source (`--explorer`) | the explorer's block hash for the tx equals lightwalletd's; its value balance equals the fee when the payment stayed shielded |

## Formats read

No format is made up here. The group key can come from:

* `ashyq-frost-group/1`: the group file written by ashyq-qor's signer (`tools/frost`, crates
  `reddsa` 0.5.1 with feature `frost`, `frost-core` 0.6.0, Zcash Foundation), or a fund file with a
  `frost` key that holds it.
* a frost-core `PublicKeyPackage` serialized with serde to JSON. frost-core 1.x / 2.x (the version
  `frost-client` in [ZcashFoundation/frost-tools](https://github.com/ZcashFoundation/frost-tools) uses):
  `header` {`version`: 0, `ciphersuite`}, `verifying_shares`, `verifying_key`, optional `min_signers`
  ([frost-core/src/keys.rs](https://github.com/ZcashFoundation/frost/blob/main/frost-core/src/keys.rs),
  [serialization.rs](https://github.com/ZcashFoundation/frost/blob/main/frost-core/src/serialization.rs)).
  frost-core 0.6: `signer_pubkeys`, `group_public`, `ciphersuite` (crate source, `src/frost/keys.rs`).
  Keys are lowercase hex; identifiers are 32-byte little-endian scalars in hex.
* the ciphersuite must be `FROST(Pallas, BLAKE2b-512)` (reddsa `src/frost/redpallas.rs`, `const ID`).

The authorization: `ashyq-frost-auth/1` JSON, or `--message-file` with `--signature` (64 bytes hex, as
frost-core's serde writes a `Signature`) and `--randomizer` (32 bytes hex).

Not read: frost-client's config file (it holds secret shares; its layout is not documented as an
exchange format) and frostd session messages. The `PublicKeyPackage` fixtures in `tests/data/frost/` were
written by hand from the struct definitions above, not produced by frost-client here (the reddsa 0.5.1
crate in the local cache does not implement serde for its RedPallas ciphersuite, so frost-core 0.6 could
not serialize one).

## Live data

[docs/runs/frost-check-2026-12-20.txt](runs/frost-check-2026-12-20.txt):

1. **ashyq-qor live run 6, testnet.** Three treasurers ran a 2-of-3 DKG; two of them authorized payout P7
   (150 000 zat); the fund paid it in tx
   [`1aca7bf3…7518`](https://testnet.cipherscan.app/tx/1aca7bf3ca5cd67c44e5b1812caa5db7128714680b03b08b6c0f162da0267518),
   block 4764092. Group, authorization and payout row are copied unchanged into
   [docs/runs/frost-ashyq-run6.json](runs/frost-ashyq-run6.json) with the sha256 of the source files.
   Result: signature PASS, amount 160 000 = 150 000 + fee 10 000 PASS, `FROST:b46da344a32cfc7e` in the memo
   PASS, tx in block 4764092 on testnet.zec.rocks PASS, the same block hash on cipherscan PASS, value
   balance 10 000 = fee PASS; address WARN (the payout text names the recipient by label).
2. The same group read from the frost-core `PublicKeyPackage` form: the same result.
3. **A signed ZIP 321 request.** A fresh 2-of-3 DKG with the same ZF crates; signers 1+2 and 2+3 each
   signed the link in `tests/data/frost/request.txt`; the secret shares were deleted after signing. PASS,
   with address, amount and memo bound.
4. Refused: one share's signature (FAIL signature), and the signed link against the same link asking
   0.015 instead of 0.0015 (FAIL: amount differs).

## What this is not

* The on-chain transaction of run 6 was signed by the fund's one wallet key; FROST authorized the payout
  in ashyq-qor's software. A spend whose Orchard signature is itself FROST-made (the ZF `zcash-sign` and
  `frost-client` flow over a PCZT) was not run here, and this tool does not recompute a transaction's
  sighash, so it cannot show that a signature is the one inside an Orchard spend.
* Interoperability shown: the authorization made by one implementation (Rust, ZF crates) verifies in an
  independent one (this Python code), and the group key reads from both the ashyq and the frost-core
  layouts. Not shown: a signing session between two different FROST implementations.

Tests: [tests/test_frost_check.py](../tests/test_frost_check.py).

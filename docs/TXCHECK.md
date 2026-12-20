# txcheck: the built transaction against the request, before broadcast

`zip321 guard` checks a payment request. `zip321 txcheck` checks the transaction a wallet built from it,
signed or not, before anyone broadcasts it. A wallet bug, a plugin or a tampered builder that pays someone
else, another amount or another memo, adds an output, or burns the balance in the fee is caught here.

```
python -m zip321 txcheck --tx @tx.hex --uri "zcash:utest1...?amount=0.001&memo=..." --ufvk @wallet.ufvk.txt \
    [--spent-zat N] [--transparent-in-zat N] [--own-address ADDR ...] [--max-fee-zat N] [--json]
```

Exit code: `0` MATCH, `1` MISMATCH (with reasons), `2` a file cannot be read. Every error in the
transaction or the key fails closed as MISMATCH (`INVALID_TX`, `INVALID_KEY`).

The same check is the MCP tool `check_transaction` (`python -m zip321 mcp --ufvk @wallet.ufvk.txt
[--policy policy.json]`), next to `check_payment_request`. Only a viewing key is given to the server: it can
read the wallet's transactions, it cannot spend.

## What is checked

Input: the raw transaction (v5, ZIP 225, or v6, which is v5 plus an Ironwood bundle in the Orchard format),
the ZIP 321 request, and the payer's Unified Full Viewing Key (the Orchard part is required).

| | how |
|---|---|
| Recipients | every payment of the request needs one output to the same receiver: the Orchard receiver (11-byte diversifier + pk_d) or the transparent script. A unified address in the request is matched by any of its receivers; paying a less private one warns `POOL_DOWNGRADE` |
| Amounts | exact, in zatoshi |
| Memos | the 512-byte memo field, exactly the request's memo padded with zeros; no memo in the request means `0xF6` (no memo), anything else warns `MEMO_ADDED` |
| Network | the request, the key and the addresses must be on one network |
| No other outputs | every output must be a payment, change the internal IVK proves is this wallet's, a payment to the wallet's own external address, or an address given with `--own-address`. Anything else is `EXTRA_OUTPUT`; a second output to a payee is `DUPLICATE_OUTPUT` |
| Fee | transparent in - transparent out + value balances of Sapling, Orchard and Ironwood. Compared with ZIP 317: marginal fee x max(2, logical actions); 1000 zat per action since ZIP 2009 (testnet from height 4465026, mainnet from 3590000), 5000 before. A fee above the 5000-zat rule (or `--max-fee-zat`) is `FEE_TOO_HIGH`; between the two it warns `FEE_ABOVE_CONVENTIONAL`; below it warns `FEE_BELOW_ZIP317` |
| Note integrity | each opened note is checked the way a wallet checks a note it receives: epk = [esk] g_d for the esk the rseed gives, and cmx = NoteCommit of the note (Sinsemilla; ZIP 2005 rcm for Ironwood notes). A ciphertext that does not describe the note committed on chain is `NOTE_MISMATCH` |
| Hidden value | an output no key opens is `UNREADABLE_OUTPUT`. With `--spent-zat` (the shielded notes the transaction spends), the balance shows how much those outputs carry: 0 is zero-value padding (warning `PADDING_OUTPUTS`), more is `HIDDEN_VALUE` |

How shielded outputs are opened, all in pure Python (Pallas, hash-to-curve, Sinsemilla, ChaCha20-Poly1305):

1. the internal incoming viewing key (ZIP 32 internal scope). librustzcash wallets (zecd, zcash-devtool,
   Zashi) send change with no outgoing key, so only the wallet's internal address can read it: opening it
   with the internal IVK proves it is change to this wallet;
2. the external IVK: a payment to the wallet's own address;
3. the external outgoing viewing key: `out_ciphertext` gives pk_d and esk, esk opens the note. This is
   what the wallet pays to others. If such a note's pk_d is [ivk] g_d for one of the wallet's IVKs, it is
   the wallet's own; otherwise it is to someone else;
4. the internal OVK, the same way. A note sealed with the internal OVK to an address that is not the
   wallet's is `EXTRA_OUTPUT`: the key a ciphertext opens with is not taken as proof of ownership.

## Evidence

Tests: `tests/test_txcheck.py`, on `tests/data/txcheck-vectors.json` (rebuilt byte for byte by
`tools/make_txcheck_vectors.py`, fixed seed). Real notes, made the way a wallet makes them: a correct
transaction is MATCH (v5 Orchard, v6 Ironwood, transparent); a swapped address, a 5x amount, another memo,
no memo, an extra output, a hidden output, unproven padding, a fee 10x ZIP 317, a flipped ciphertext byte, a
truncated transaction, a mainnet request with a testnet key, a duplicate payment, a fake change output
sealed with the payer's internal OVK, and a note whose commitment is for another note are MISMATCH with the
named reasons. The cryptography is tested on the official Orchard key vectors (OVK, internal OVK, IVK,
default address, note commitment) and RFC 8439 (ChaCha20, Poly1305).

Live on Zcash testnet, 2026-12-20 ([runs/txcheck-2026-12-20.txt](runs/txcheck-2026-12-20.txt),
`tools/txcheck_live.py`). The payer is a zcash-devtool wallet ([live/txcheck-payer.ufvk.txt](live/txcheck-payer.ufvk.txt));
transactions are built as PCZTs (create, prove, sign) and extracted, not sent:

| | txid | txcheck | sent |
|---|---|---|---|
| built for another recipient than the request | `d8b99963ff8bfdc3b57584fca2329bf311b4d958e8e8f104ff524ddd6230bfb8` | MISMATCH: `RECIPIENT_MISSING`, `EXTRA_OUTPUT` | no: zecd later answers "No such mempool or blockchain transaction" |
| built for the request (0.001 TAZ, memo) | [`39e73c6f7a520c3aab876b8a9c4c484bd01f3e9cf923e68cf4909028b1e69421`](https://testnet.cipherscan.app/tx/39e73c6f7a520c3aab876b8a9c4c484bd01f3e9cf923e68cf4909028b1e69421) | MATCH: payment, change proven by the internal IVK, fee 0.00002 = ZIP 317 | yes, the checked bytes with `sendrawtransaction`; mined at height 4765080 |

Both transactions are in the test vectors (`"live"`). The run log also records one mistake: the run itself
warned `FEE_BELOW_ZIP317` because txcheck still used the 5000-zat fee; the rule was corrected for ZIP 2009
after the run, and the same bytes now check with no warning.

Two transactions of zecd (0.11.0-rc1) were also opened with its wallet's UFVK while this was built: the
payment by the external OVK, change by the internal IVK, both commitments recomputed.

## What it does NOT check

- **Sapling outputs** are opened with the external Sapling keys of the UFVK only (incoming and outgoing viewing
  key, zip321/sapling.py: Jubjub, the Sapling key agreement, the windowed Pedersen note commitment cmu, all
  recomputed; checked against the official zcash-test-vectors in `tests/test_sapling.py`). The ZIP 32 internal
  Sapling keys are not derived, so Sapling change is unreadable: accepted only as proven zero-value padding with
  `--spent-zat`. Since NU8 a transaction with Sapling outputs spends only Sapling notes.
- **Transparent input values** are not in a transaction. Without `--transparent-in-zat` a transaction
  that spends transparent inputs is `FEE_UNKNOWN`.
- **Proofs, signatures and value commitments** are not verified. The value balance is taken as written;
  the node checks that it is consistent with the proofs when the transaction is broadcast.
- **Without `--spent-zat`, unopened outputs are refused**, also harmless padding: the spent notes are not
  in the transaction (only their nullifiers), so the caller gives their sum.
- **The PCZT format is not parsed.** txcheck reads the transaction extracted from the signed PCZT. The
  live run uses two local additions to zcash-devtool, [tools/zcash-devtool-txcheck.patch](../tools/zcash-devtool-txcheck.patch):
  `pczt extract` writes the raw transaction to a file (upstream it only prints the txid), and `pczt sign`
  signs Ironwood spends (upstream it skips them, so extraction fails with `MissingSpendAuthSig`).
- **zecd builds and sends in one call** (`z_sendmany`); it has no RPC that returns a transaction without
  broadcasting it, so a zecd-built transaction can only be checked after it is sent.
- **Expiry and lock time** are reported in the JSON, not checked.
- Shielded outputs paid with an OVK other than the wallet's (a builder that sets a custom OVK) cannot be
  opened: they are unreadable outputs, refused as above.

# Checking a wallet backup without revealing it

A Zcash wallet backup is a BIP 39 phrase plus a birthday height (the block the restored wallet starts
scanning from). It usually fails quietly: a word copied wrong, two words swapped, or a birthday later
than the first payment, which a restore then never finds. `python -m zip321 recovery-check` checks all of
that and prints positions and counts, never a word.

```
python -m zip321 recovery-check --ask --birthday 3100000 --live          # hidden prompt, mainnet tip
python -m zip321 recovery-check --phrase-file backup.txt --birthday 4762577 --network test \
    --live --first-txid <txid of the first payment received>
python -m zip321 recovery-check --birthday 4762577 --network test --tip 4765000   # birthday only, offline
```

The phrase comes from a file, stdin (`-`) or a hidden prompt (`--ask`); it is not accepted as a command
line argument (shell history). Exit 0 well formed, 1 a check failed, 2 bad input.

## Checks

| Check | Result |
|---|---|
| length | 12, 15, 18, 21 or 24 words (BIP 39); a note when not 24, the length Zcash wallets write |
| words | every word in the BIP 39 English list; the positions of those that are not, and whether the first four letters fit one word (a spelling slip; BIP 39 words are unique in their first four letters) |
| checksum | the last bits of the word indices equal the first bits of sha256(entropy); if not, the adjacent positions whose swap would make it valid |
| birthday | at or after Sapling activation (mainnet 419 200, testnet 280 000); a note when before NU5 |
| birthday vs tip | not after the current tip (`--tip`, or `--live`: lightwalletd `GetLatestBlock`) |
| birthday vs first payment | not after the block of the first payment the wallet received (`--first-txid`, looked up with `GetTransaction`) |
| no birthday (`--no-birthday`) | WARN: the restore scans from Sapling activation, the slowest case |

Nothing derived from the phrase is printed: for every valid phrase of one length the report is the same,
byte for byte (`test_cli_output_does_not_depend_on_the_words`). The words are not written to disk or sent
anywhere; the only network calls are the two read-only height lookups.

## Test vectors

The official BIP 39 English vectors (24, of 12, 18 and 24 words) from
[trezor/python-mnemonic](https://github.com/trezor/python-mnemonic/blob/b57a5ad77a981e743f4167ab2f7927a55c1e82a8/vectors.json),
the reference implementation BIP 39 links, are in `tests/data/bip39-vectors-english.json`. For each the
test recomputes the entropy and, with passphrase `TREZOR`, the 64-byte seed (PBKDF2-HMAC-SHA512), and both
match the vector. `zip321 scan` finds these phrases and their BIP 32 `xprv` keys in that file, as it should: they are public test data.

## Live run

[docs/runs/recovery-check-2026-12-20.txt](runs/recovery-check-2026-12-20.txt), against testnet and
mainnet tips (read-only): the kit's own receiving wallet from [LIVE_PAYMENT.md](LIVE_PAYMENT.md),
birthday 4762577, first payment at block 4763020: PASS; the same with a birthday written 100 blocks late:
FAIL, the first payment would never be found; a vector with words 7 and 8 swapped and a mainnet birthday
in the future: FAIL, with "swapping adjacent positions 7-8" and how far ahead of the tip.

## Not done

* No key derivation: the tool cannot say that a phrase belongs to a given wallet or address (that needs
  ZIP 32 derivation to a viewing key, not implemented here).
* BIP 39 passphrases and non-English word lists are not checked.
* Wallet-specific backups (for example a wallet's encrypted export file) are not read.

Tests: [tests/test_recovery.py](../tests/test_recovery.py).

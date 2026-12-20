# refund-check: did the refund arrive?

A swap, an exchange or a shop owes a customer a refund and says "sent, here is the txid". `zip321 refund-check`
answers whether it arrived, from the chain and the customer's viewing key, not from the provider's word:

```
python -m zip321 refund-check --request "zcash:utest1...?amount=0.0003&memo=..." --txid <64 hex> \
    --ufvk @customer.ufvk.txt [--provider-ufvk @provider.ufvk.txt] [--min-confirmations 3] [--json]
```

| verdict | meaning | exit |
|---|---|---|
| `REFUNDED` | the requested amount (or more, warning `OVERPAID`) reached the requested address, with enough confirmations | 0 |
| `SHORT` | it reached the customer, but less than requested: the missing amount is named | 1 |
| `WRONG_ADDRESS` | nothing reaches the customer; the transaction pays someone else (a transparent output, or a shielded one the provider's outgoing viewing key opens) | 1 |
| `NOT_FOUND` | no such transaction on chain or in the mempool; or it expired unmined; or it pays nothing this key can read (with `SAPLING_NO_KEY` when it has Sapling outputs and the key has no Sapling part) | 1 |
| `PENDING` | in the mempool or fewer confirmations than `--min-confirmations`; `expected` says the verdict it will have, `next_step` the expiry height | 3 |
| no verdict | the request, a key or the transaction cannot be used, the lookup failed, or the key does not own the refund address | 2 |

The request is the ZIP 321 link the refund was asked with (refund address, amount, memo). The transaction is read
by txid from a lightwalletd server (`GetTransaction`, read-only; only the txid is sent, never a key; default
`testnet.zec.rocks` / `zec.rocks`, any with `--lightwalletd`), or given as raw hex with `--tx` and `--confirmations`
(offline). Warnings: `MEMO_MISMATCH` / `MEMO_MISSING` (the refund does not carry the request's memo: maybe the
refund of another order), `OTHER_ADDRESS_SAME_WALLET`, `PAID_ELSEWHERE_TOO`, `NOTE_MISMATCH`, `UNREADABLE_OUTPUTS`,
`SAPLING_NO_KEY`.

## For a support desk

The text report ends with **next step** and **ask the provider**, written to be pasted into a ticket. From the live
run below, the short refund:

```
REFUND CHECK: SHORT
  0.00025 ZEC of 0.0003 ZEC arrived: 0.00005 ZEC (16.7 %) missing
  ...
  next step: partly refunded: keep the case open for the difference
  ask the provider:
    1. why 0.00005 ZEC was deducted (the transaction's own fee is 0.0001 ZEC); which fee or rate their terms allow
    2. the missing 0.00005 ZEC to utest1slv9... with memo 'refund R-2 zip321-kit 2026-12-20', and its txid
```

For `WRONG_ADDRESS`: why that address, the refund address they have on file, a new refund to the right one. For
`NOT_FOUND`: the exact txid, whether it was broadcast, or (when the transaction exists but nothing reaches the key)
the address they paid and their outgoing viewing key for it. For `PENDING`: how many blocks to wait and the height at
which it expires. When the missing amount equals the transaction's fee, the report says the fee was probably deducted.

`--json` gives the same as `zip321-kit/refund-check/v1`: `verdict`, `expected`, `requested_zat`, `received_zat`,
`difference_zat`, `confirmations`, `expiry_height`, every output with its role, `warnings`, and
`support.next_step` / `support.ask_provider`.

**MCP.** `python -m zip321 mcp --refund-ufvk @customer.ufvk.txt` offers the tool `check_refund` (arguments `uri` and
`txid`, or `tx_hex` with `confirmations`). The key is fixed by whoever starts the server, so nothing the model writes
can make another key's refund look received. A failed lookup is an error, never `REFUNDED`.

## How it reads the transaction

Orchard and Ironwood outputs are trial-decrypted with the customer's external and internal incoming viewing keys
(pure Python, zip321/txcheck.py), Sapling outputs with the external Sapling incoming viewing key (zip321/sapling.py),
and every opened note is recomputed against its note commitment (cmx for Orchard, cmu for Sapling), so a ciphertext
cannot claim a value the chain does not hold. A request whose Orchard or Sapling receiver is not derived from the
given key (pk_d = [ivk] g_d) is refused before anything is read: a wrong key cannot turn into "nothing arrived".
Transparent outputs are public and matched against the refund address by script. With `--provider-ufvk`, the
provider's outgoing viewing keys open what it paid to anyone, and its incoming keys recognise its change: that is how
a shielded refund to a wrong address becomes `WRONG_ADDRESS` instead of `NOT_FOUND`.

## Live on testnet, 2026-12-20

[runs/refund-check-2026-12-20.txt](runs/refund-check-2026-12-20.txt), `tools/refund_live.py`. Provider: a testnet zecd
wallet sending with `z_sendmany`. Customer: a wallet whose viewing key is public
([live/refund-customer.ufvk.txt](live/refund-customer.ufvk.txt)); the provider's viewing key is
[live/refund-provider.ufvk.txt](live/refund-provider.ufvk.txt). Each request asked 0.0003 TAZ with its own memo. Every
check is the real command with `--txid`, reading from the public lightwalletd `testnet.zec.rocks`; the raw
transactions are in [live/refund-live.json](live/refund-live.json) and replayed by `tests/test_refund.py`.

| order | what the provider did | txid | refund-check |
|---|---|---|---|
| R-1 | 0.0003 to the refund address, right memo | [`9be9a2a6…8866`](https://testnet.cipherscan.app/tx/9be9a2a6ce1ab72963431483e20614e8dc9b0de61bdb4f4063c31b813a908866) | at once, in the mempool: `PENDING (once confirmed: REFUNDED)`, exit 3; at 8 confirmations, block 4765374: `REFUNDED`, exit 0 |
| R-2 | 0.00025 to the refund address | [`76c5f488…0801`](https://testnet.cipherscan.app/tx/76c5f488b9dc46551ae79f19439c43eecf5a6797c6df8e1bdaf89385b7c00801) | `SHORT`, 0.00005 ZEC missing, exit 1 |
| R-3 | 0.0003 to another wallet's address | [`05c4a723…2f63`](https://testnet.cipherscan.app/tx/05c4a72385876e394e01299192fea0187b87d5569daf72d00a7074b57fc12f63) | customer's key alone: `NOT_FOUND` (exists, nothing reaches the key), exit 1; with the provider's key: `WRONG_ADDRESS`, names the address it went to, exit 1 |

A txid that is not on chain (any made-up 64 hex) is `NOT_FOUND` from the same lookup.

## Sapling refunds

A refund to a Sapling address (`ztestsapling1...`, `zs1...`, or a Unified Address with a Sapling receiver) is read
with the Sapling part of the customer's UFVK (ak, nk, ovk, dk; ZIP 316): ivk = CRH^ivk(ak, nk), the shared secret
[8 ivk] epk, the note decrypted (ChaCha20-Poly1305), then g_d = DiversifyHash(d), pk_d = [ivk] g_d, epk = [esk] g_d
with esk from rseed (ZIP 212) and cmu = the windowed Pedersen commitment of the note, all recomputed. The provider's
Sapling outgoing viewing key opens what it paid to a Sapling address (`WRONG_ADDRESS`). Pure Python, no new
dependency.

Evidence:

- the official [zcash-test-vectors](https://github.com/zcash/zcash-test-vectors) (`tests/data/sapling-vectors.json`):
  10 key-component vectors (ivk, pk_d, cmu) and 10 note-encryption vectors (open by ivk, recover by ovk), all equal;
- live, the Sapling addresses that two real zecd wallets gave (`z_getaddressforaccount 0 ["sapling"]`) are owned by
  their published UFVKs by this code (pk_d = [ivk] g_d), and by no other key:
  [runs/refund-check-sapling-2026-12-20.txt](runs/refund-check-sapling-2026-12-20.txt);
- `tests/test_sapling.py`: REFUNDED, SHORT, NOT_FOUND, WRONG_ADDRESS (provider's OVK) and a tampered cmu on Sapling
  refunds built to the wallet's own Sapling address.

**No live Sapling refund (no txid).** The provider's wallet refused to build it: "From NU8 activation, a transaction
with Sapling outputs can spend only Sapling funds", and every wallet of this machine holds Ironwood notes only. A new
Sapling output on testnet needs Sapling notes to spend; `tools/refund_sapling_live.py` sends and checks one once the
provider has them. Not done: the ZIP 32 internal Sapling keys (Sapling change of the customer is unreadable).

## Refund Desk (RefundCheck) and zip321 refund-check

[RefundCheck](https://github.com/ayanvrsn/refundcheck) solves a neighbouring problem from the provider's side. The
rows below are from its README (read 2026-12-20, nothing of it was run here).

| | Refund Desk / RefundCheck | zip321 refund-check |
|---|---|---|
| Question | Can a wallet promise a private refund before the swap; after it, what did the provider report, what does the chain show, what did the wallet record | Did the refund the customer asked for arrive: address, amount, memo, confirmations |
| Before the deposit | **Yes**: `preflight` on a signed Tidepool quote or a MAYAChain route: `yes` / `no` / `unknown` / `risk` for a private refund | No. (`zip321 guard` checks a payment link, not a provider's refund route) |
| Provider data | **Reads it**: Tidepool quotes and terminal status (Ed25519-signed), MAYAChain Midgard refund actions on mainnet | Not read: only the chain and the keys |
| Shielded receipt | From a wallet export (`z_listreceivedbyaddress` / `gettransaction` JSON): "a local wallet observation" | Decrypts the outputs itself with the viewing key and recomputes each note commitment |
| Sapling | Yes, through the wallet export (MAYAChain refunds are Sapling) | **Yes**: decrypted with the Sapling viewing key, cmu recomputed (official test vectors; no live Sapling refund, see above) |
| Wrong address, shielded | Compares the provider's reported recipient with the observer's output | `WRONG_ADDRESS` from the provider's outgoing viewing key; without it, `NOT_FOUND` with what to ask |
| Memo | Not compared (its wallet file carries no memos) | Compared with the request's memo, byte for byte |
| Unconfirmed | Checks confirmations in the wallet export | `PENDING` with the expected verdict and the expiry height |
| Node | Its own Zcash observer / node exports | None: a public lightwalletd, or raw hex offline |
| Live evidence | A recorded Tidepool Testnet refund (transparent output) and a recorded MAYAChain **regtest** run, replayed offline | Three refunds sent on testnet today, three txids, `PENDING` / `REFUNDED` / `SHORT` / `NOT_FOUND` / `WRONG_ADDRESS` from the real lookups |
| Interface | **Web app (Refund Desk) with an offline case import**, CLI, Homebrew package, release gate | CLI, JSON, MCP tool `check_refund` |
| Privacy question | **Separates** "output shielded" from "provider kept the refund details private" | Not addressed: it answers receipt, not confidentiality |

Where RefundCheck is stronger: it works before the money moves (preflight), it speaks the providers' APIs and checks
their signatures, it has a support UI, and it asks the privacy question this tool does not.
Where refund-check is stronger: it needs no wallet export and no node, it reads shielded outputs cryptographically
with the receiver's key, it checks the memo and shows a shielded wrong address, and its evidence is live testnet
transactions, not a replay.

## What it does NOT check

- **Sapling change** (the ZIP 32 internal Sapling keys) is not derived; Sapling payments are read (see above).
  Transparent outputs are matched by script, but whether the key owns a transparent refund address is not checked
  (Orchard and Sapling receivers are).
- **The txid of offline hex** is not recomputed (ZIP 244): with `--tx` the given hex is trusted to be the refund.
  With `--txid`, lightwalletd returns the transaction for that txid.
- **One lightwalletd** answers the lookup. A server that hides a transaction makes it `NOT_FOUND`, never `REFUNDED`;
  a server that lies about the height changes the confirmation count (`zip321 monitor --consensus` compares servers).
- **A refund split over several transactions** is checked one txid at a time: two partial refunds are two `SHORT`
  reports whose amounts the desk adds.
- **Which order a refund belongs to** is told only by the memo and the amount; a provider that refunds without a memo
  gets `MEMO_MISSING`, not a verdict on the order.
- Proofs and signatures are not verified; a mined transaction was verified by the network.

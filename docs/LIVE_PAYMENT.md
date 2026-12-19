# One real testnet payment from a link this kit built

On 2026-12-19 a link made by `python -m zip321 make` was paid on Zcash testnet,
and the memo arrived byte for byte in the receiving wallet.

| | |
|---|---|
| Transaction id | `9f76e7ed02d46e7eb6901926d2b4aaf52960d4c2c45a2acec072cfa5bce23817` |
| Block height | **4762687** (Zcash testnet) |
| Amount | 0.001 TAZ |
| Pool | `ironwood` on both sides (payments to Orchard receivers land there on today's testnet) |
| Memo sent and received | `zip321-kit live test 2026-12-19: this link was built by python -m zip321 make` (77 bytes) |
| Receiving wallet | a fresh zecd wallet made only for this test; its viewing key [`live/kitrecv.ufvk.txt`](live/kitrecv.ufvk.txt), birthday [`live/kitrecv.birthday.txt`](live/kitrecv.birthday.txt) |
| Paying wallet | the dedicated testnet sealer wallet of our sister project mor (its viewing key is published in that repository) |
| QR of the link | [`live/payment-qr.svg`](live/payment-qr.svg) |

## What was run

1. A receiving address: a new Orchard-only unified address of the receiving wallet
   (`getnewaddress "" orchard` on zecd 0.11.0-rc1).
2. The link, made by this kit:

   ```
   $ python -m zip321 make --to utest179hywkq2nhwwu5mjkx4gmvuy0sml3hx6uykmn4mzjn2p7tnmqpjdggc9h3k9qjyg29a3h2az9eu6ryf9nhpzkz3dxy3hx8y5jy4wvkfa --amount 0.001 --memo "zip321-kit live test 2026-12-19: this link was built by python -m zip321 make" --network test --svg docs/live/payment-qr.svg
   QR saved to docs/live/payment-qr.svg
   note: the memo is readable by anyone who sees this link or QR code.
   zcash:utest179hywkq2nhwwu5mjkx4gmvuy0sml3hx6uykmn4mzjn2p7tnmqpjdggc9h3k9qjyg29a3h2az9eu6ryf9nhpzkz3dxy3hx8y5jy4wvkfa?amount=0.001&memo=emlwMzIxLWtpdCBsaXZlIHRlc3QgMjAyNi0xMi0xOTogdGhpcyBsaW5rIHdhcyBidWlsdCBieSBweXRob24gLW0gemlwMzIxIG1ha2U
   ```

3. Paying it. zecd has no `zcash:` URI handler, so the link was read with this
   kit's own parser and its fields were passed to zecd unchanged:

   ```python
   req = zip321.uri.parse(link, network="test")
   p = req.payments[0]          # 1 payment, 0.001 ZEC, memo 77 bytes, network test
   opid = rpc.call("z_sendmany", "ANY_ORCHARD",
                   [{"address": p.address, "amount": float(p.amount_zec), "memo": p.memo.hex()}])
   rpc.call("z_waitforoperation", opid, 300)   # status success, txid 9f76e7ed...3817
   ```

4. Checking both wallets with `z_listtransactions` after the block was mined:

   ```
   receiver (zip321-kit wallet): category=receive pool=ironwood amount=0.001 block=4762687 status=mined memo='zip321-kit live test 2026-12-19: this link was built by python -m zip321 make'
   payer (mor sealer wallet): category=send pool=ironwood amount=-0.001 block=4762687 status=mined memo='zip321-kit live test 2026-12-19: this link was built by python -m zip321 make'
   ```

To check it yourself, load `live/kitrecv.ufvk.txt` into a watch-only zecd wallet
with the birthday from `live/kitrecv.birthday.txt` (`zecd init --ufvk=... --birthday=...`)
and list its transactions.

## What this does not show

- The link was not scanned or opened in a mobile wallet (Zashi, Zodl, Zingo,
  Unstoppable). It shows that the address, amount and memo encoded by this kit
  are the ones a real Zcash transaction carried, not how any particular wallet
  app reads the link.
- One payment, testnet only. Mainnet was not used.

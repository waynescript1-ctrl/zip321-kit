# Real testnet payments from links this kit built

Two payments, both on Zcash testnet: the first paid by a desktop wallet with the link's fields passed
unchanged, the second scanned as a QR code and paid in a mobile wallet app (on an Android emulator).

## 1. Desktop wallet, memo checked byte for byte

On 2026-12-19 a link made by `python -m zip321 make` was paid on Zcash testnet,
and the memo arrived byte for byte in the receiving wallet.

| | |
|---|---|
| Transaction id | [`9f76e7ed02d46e7eb6901926d2b4aaf52960d4c2c45a2acec072cfa5bce23817`](https://testnet.cipherscan.app/tx/9f76e7ed02d46e7eb6901926d2b4aaf52960d4c2c45a2acec072cfa5bce23817) |
| Block height | **4762687** (Zcash testnet) |
| Amount | 0.001 TAZ |
| Pool | `ironwood` on both sides (payments to Orchard receivers land there on today's testnet) |
| Memo sent and received | `zip321-kit live test 2026-12-19: this link was built by python -m zip321 make` (77 bytes) |
| Receiving wallet | a fresh zecd wallet made only for this test; its viewing key [`live/kitrecv.ufvk.txt`](live/kitrecv.ufvk.txt), birthday [`live/kitrecv.birthday.txt`](live/kitrecv.birthday.txt) |
| Paying wallet | the dedicated testnet sealer wallet of our sister project mor (its viewing key is published in that repository) |
| QR of the link | [`live/payment-qr.svg`](live/payment-qr.svg) |

### What was run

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

## 2. Scanned and paid in a mobile wallet (Unstoppable KZ, Android emulator)

On 2026-12-19 the donation link of the fund in our sister project Ashyq Qor, built with this kit, was shown as a QR
code, scanned by Unstoppable KZ (our Kazakhstan edition of Unstoppable Wallet) running on an Android emulator, and
paid. The full path of that donation, from link to sealed report, is in
[ashyq-qor `docs/PATH_LIVE.md`](https://github.com/waynescript1-ctrl/ashyq-qor/blob/main/docs/PATH_LIVE.md).

| | |
|---|---|
| Transaction id | [`37dad24120f0c1317638b22f7958204b90a239588590ec3d637a3f5a96b50019`](https://testnet.cipherscan.app/tx/37dad24120f0c1317638b22f7958204b90a239588590ec3d637a3f5a96b50019) |
| Block height | **4763020** (Zcash testnet) |
| Amount | 0.002 TAZ |
| Memo | `AQ1\|auyl-mektep\|115X5DVS\|path live: one donation` |
| Paying wallet | [Unstoppable KZ](https://github.com/waynescript1-ctrl/unstoppable-kazakhstan), Android emulator, QR scanned |
| Record | [`live/path-live.json`](live/path-live.json): the `make` inputs, the link and the transaction |

The link is rebuilt from the recorded inputs by `tests/test_live_links.py`, byte for byte:

```
$ python -m zip321 make --to utest1y28lfjqqce8f6uurmlheazhftwkplamz2vdmvt2evkpdymd5lzh4eaawn5zqv9l0d99smzgx4fm4nd07d73k5vkdvqmdjq9d6ycnl8jg --amount 0.002 --memo "AQ1|auyl-mektep|115X5DVS|path live: one donation" --label "Ashyq Qor auyl-mektep" --network test --svg qr.svg
zcash:utest1y28lfjqqce8f6uurmlheazhftwkplamz2vdmvt2evkpdymd5lzh4eaawn5zqv9l0d99smzgx4fm4nd07d73k5vkdvqmdjq9d6ycnl8jg?amount=0.002&memo=QVExfGF1eWwtbWVrdGVwfDExNVg1RFZTfHBhdGggbGl2ZTogb25lIGRvbmF0aW9u&label=Ashyq%20Qor%20auyl-mektep
```

The fund saw the transaction with its viewing key, with this amount and this memo (ashyq-qor, step 4 of
`PATH_LIVE.md`). That Unstoppable KZ sent it is recorded in that wallet's repository, not here.

## What this does not show

- Mobile wallets: one app, Unstoppable KZ, scanned and paid one of these links, on an Android emulator, not on
  a physical phone. Zingo × ZNS (our Zingo build) opened the same link and showed its review screen, then was
  cancelled and paid nothing (ashyq-qor `PATH_LIVE.md`, step 3). Zashi, YWallet and other wallet apps were not run.
- Two payments, testnet only. Mainnet was not used.

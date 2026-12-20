# Wallet behavior

ZIP 321 says what a link means. It does not say what a given wallet shows the payer. This page
lists what real wallets do with the links that differ most, from
[appliedzcash.com, Batch payouts](https://appliedzcash.com/patterns/batch-payouts/reference/) and
[Payment links](https://appliedzcash.com/basics/payment-links/reference/) (text CC0 1.0). Rows marked
`tested` were tested in November 2026 per appliedzcash.com. Rows marked `source-only` come from the
wallet's source code or changelog, as that page states; nobody here ran them.

The same table is `WALLETS` in [`zip321/wallets.py`](../zip321/wallets.py); a test keeps the two in step.

## Multi-payment URIs

| wallet | version | evidence | behavior | note |
|---|---|---|---|---|
| Zkool | 6.35.0 | tested | accepts | shows each payment's address, amount and memo |
| Zingo PC | 2.0.29 | tested | accepts | shows each payment and the total |
| Zingo mobile | 2.1.1 | tested | partial | reads payment 1 only |
| Zingo mobile | 3.1.0 | source-only | partial | same code as 2.1.1 |
| Vizor | 0.0.65 | tested | partial | reads payment 1 only |
| Vizor | 0.0.67 | source-only | refuses | refuses multi-payment URIs |
| Zodl Android | 3.19.0-3.21.2 | source-only | hidden_payment | shows payment 1 for review, but signs and sends all payments (changelog) |
| Zodl Android | 3.22.0 | source-only | refuses | refuses multi-payment URIs |
| Zafu | 29.11.0 (extension) | source-only | refuses | pays one address at a time |
| Veylor | Android 1.0.8, desktop 0.9.6 | source-only | refuses | keeps only payment 1's address, no amount |
| Cake Wallet | 6.6.1 | source-only | partial | reads address and amount of payment 1; ignores its memo and the rest |
| Unstoppable | Android 0.53.2, iOS 0.53 | source-only | empty_recipient | ignores the `address` parameter; Android fills only payment 1's amount |
| Zipher | 1.16.0 | source-only | empty_recipient | empty recipient like Unstoppable; shows payment 1's memo as base64 text |
| Edge | 4.53.1 | source-only | refuses | refuses ZIP 321 URIs without an address in the path; no multi-payment check |
| Zallet | 0.1.0-beta.4 | source-only | no_zip321 | reads no ZIP 321 URIs; `z_sendmany` takes a JSON recipient list |

`hidden_payment` is the dangerous one: the payer reviews one amount and pays the sum of all of them.

## Statements without a wallet name

From the Payment links page:

- "Some wallets change binary memos and control characters. Use one line of printable ASCII."
- Some wallets let the payer change the amount, so the shop compares the value received with the order
  (the kit's `check-invoice` compares a link with an invoice, not what was paid).
- Some wallets refuse a request with a second payment or a zero amount; others pay only the first payment
  and show no error.

## What the kit reports

These are notes, not ZIP 321 errors: a link that has them is still valid.

| code | when | where |
|---|---|---|
| `WALLET_HIDDEN_PAYMENT` | more than one payment | `lint` (`wallet_notes`), `guard` warning, `privacy` |
| `WALLET_MULTI_PAYMENT` | more than one payment: which wallets read payment 1 only, refuse, or leave the recipient empty | same |
| `WALLET_ADDRESS_PARAM` | nothing after `zcash:`, the address is only in `address=`: Unstoppable and Zipher ignore it, Edge refuses | same |
| `WALLET_MEMO_BYTES` | a memo that is not one line of printable ASCII (0x20-0x7E) | same |

The guard never denies on these; an agent reading the verdict sees them under `warnings`. A
multi-payment link built by `zip321.build` puts every address in `address`, `address.1`, ...; for
wallets that need a path address, write payment 0's address right after `zcash:` (ZIP 321 allows both).

## Fees

The kit computes no fees. For reference, the Batch payouts page states: from block 3,590,000, ZIP 2009
sets 1,000 zatoshis per logical action; the older ZIP 317 rule charges 5,000 zatoshis per action.

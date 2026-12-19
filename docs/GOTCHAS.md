# Zcash payment-link gotchas we met

Only things this repository checks: each row has a vector id (in `zip321/vectors/zip321-vectors.json`) or a test.
`tests/test_gotchas.py` fails if a vector id named here disappears.

| Gotcha | What goes wrong | How the kit handles it | Vector / test |
|---|---|---|---|
| Percent-decoding before parsing | `amount=1%30` becomes `amount=10`: a link that reads "1" asks for 10 ZEC. ZIP 321 allows `%xx` only in label, message and unknown parameters ([F2](FINDINGS.md)) | parses the raw query; `%` in address, amount, memo or a parameter name is `PERCENT_NOT_ALLOWED` | `zip-invalid-pct-in-amount`, `zip-invalid-pct-in-name`, `zip-invalid-pct-in-address`, `memo-pct` |
| Memo is base64url without padding | `=` padding, `+` and `/` (standard base64) make a different, wrong memo or a refusal | strict decoder: unpadded, alphabet `-_` only, and canonical (one memo, one encoding) | `memo-padded`, `memo-plus`, `memo-slash`, `memo-noncanonical`, `memo-dash-underscore` |
| Memo size | 513 bytes does not fit the 512-byte memo field | `MEMO_TOO_LONG` | `memo-512`, `memo-513` |
| Memo to a transparent address | a transparent address cannot carry a memo, so it would be dropped silently | `MEMO_ON_TRANSPARENT` for t1, t3, tm, t2 and TEX | `memo-to-t1`, `memo-to-tex`, `memo-empty-to-transparent` |
| Unified address that cannot take a memo | a ZIP 316 revision 2 `tu` address may be transparent-only | memo refused unless the address has a Sapling or Orchard receiver | `addr-ua-rev2-tu-memo`, `memo-to-ua` |
| Orchard-only address, pool names in wallet output | the link carries only the address; on today's testnet a payment to an Orchard receiver is listed by zecd as pool `ironwood` ([LIVE_PAYMENT.md](LIVE_PAYMENT.md)), which confuses people who look for "orchard" | the kit never reads a pool name: it lists the address's receivers (`python -m zip321 address`) and allows a memo for an Orchard receiver | `tests/test_gotchas.py::test_orchard_only_live_link_carries_memo` |
| Mixed networks in one request | one transaction cannot pay a mainnet and a testnet address | `MIXED_NETWORKS`; with a network chosen, the other one is `NETWORK_MISMATCH` | `addr-mixed-networks`, `network-context-mismatch` |
| Decimal comma and thousands separators | `50,00` is read as 50 by a person and as an error (or 5000) by a parser | only `digits[.digits]`, at most 8 decimals | `amount-invalid-50,00`, `amount-invalid-50,000.00`, `amount-invalid-0.123456789` |
| Bech32 case | a Sapling address in mixed case is invalid, all-uppercase is valid (QR codes use uppercase) | mixed case refused, uppercase accepted | `addr-sapling-mixedcase`, `addr-sapling-uppercase` |
| Swapped QR that keeps the total | a replaced QR asks for the same 1 ZEC but sends 0.1 of it to another recipient, or moves amounts between recipients; a check of the total alone passes it, and a Unified Address built around the merchant's own Sapling receiver plus someone else's Orchard receiver looks related | `check-invoice` compares every payment with an invoice from a second channel; addresses are equal only byte for byte, a shared receiver is reported, not accepted | `extra-recipient-same-total`, `amount-moved-between-recipients`, `ua-with-attacker-orchard` (`zip321/vectors/invoice-vectors.json`) |
| The memo is public in the link | anyone who sees the link or QR reads the memo, even though it is encrypted on-chain to a shielded address | `make` and the web page say so; transparent recipients are refused a memo | README section 3; `tests/test_cli.py` |

Not in this table on purpose: txid byte order (explorers show the reverse of the RPC bytes) and "a memo shows up only after
the wallet is fully synced". Both are true of wallets, not of payment links; this kit has no code or test for them,
so we do not claim to handle them.

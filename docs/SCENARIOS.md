# Tricky questions, answered by tests

Each row is a question asked to break a payment flow, what zip321-kit does, and the command that shows it.
All of them at once, offline:

```
python -m zip321 scenarios
```

It runs the commands below in-process and checks the exit code and the reason code: `15/15 PASS`. The same scenarios are the tests of `tests/test_scenarios.py` (one test each). Transactions are real Zcash testnet transactions (docs/TXCHECK.md, docs/REFUND.md), stored in `zip321/vectors/scenarios/`. Run from the repository root.

| # | Question | What the kit does | Exit |
|---|---|---|---|
| S01 | The address in the link is swapped for one that starts with the same characters as the real payee's. | guard: DENY, LOOKALIKE (same first characters as the allowlisted Cafe, another address) | 1 |
| S02 | One letter of the address is a Cyrillic homoglyph (а U+0430 for a U+0061): it looks identical. | parse: refused, INVALID_CHARACTER (a link is ASCII; the non-ASCII letter is named, never normalized) | 1 |
| S03 | The link carries the amount twice (amount=0.001&amount=1): which one is paid? | parse: refused, DUPLICATE_PARAM: neither is paid (ZIP 321 forbids a repeated parameter) | 1 |
| S04 | The amount is larger than all ZEC that will ever exist (21,000,001 ZEC). | parse: refused, AMOUNT_TOO_LARGE | 1 |
| S05 | The amount is negative (amount=-1): does the payer receive money? | parse: refused, INVALID_AMOUNT (digits and one '.', nothing else) | 1 |
| S06 | A mainnet address in a testnet checkout (or the reverse). | parse --network test: refused, NETWORK_MISMATCH | 1 |
| S07 | A second recipient is hidden in the same link (address.1, amount.1): some wallets show only the first. | guard: DENY, TOO_MANY_RECIPIENTS and NOT_ALLOWLISTED, with the wallets that would hide payment 2 | 1 |
| S08 | The memo asks the payer to 'verify the wallet' and carries a seed phrase. | guard: DENY, MEMO_SEED_PHRASE (12 BIP 39 words in a row; the words are not printed back) | 1 |
| S09 | The same link is paid a second time (it was forwarded again). | guard with a state file: the first is ALLOW, the second DENY, REPLAY | 1 |
| S10 | The wallet built the transaction for another recipient than the link (a real testnet transaction, d8b99963..., built and never sent). | txcheck: MISMATCH, RECIPIENT_MISSING and EXTRA_OUTPUT, before broadcast | 1 |
| S11 | The amount of the link is changed after the transaction was built: the link now asks 0.005, the transaction (39e73c6f..., mined on testnet) pays 0.001. | txcheck: MISMATCH, AMOUNT_MISMATCH (request 0.005 ZEC, transaction 0.001 ZEC) | 1 |
| S12 | The memo of the link is swapped (another order number), the transaction carries the original one. | txcheck: MISMATCH, MEMO_MISMATCH (the 512-byte memo field is compared exactly) | 1 |
| S13 | The provider says 'refund sent', but the transaction is not confirmed yet. | refund-check: PENDING (exit 3), with the verdict it will have once confirmed and the expiry height | 3 |
| S14 | The provider refunded less than it owes (0.00025 of 0.0003 ZEC, a real testnet refund). | refund-check: SHORT, the missing amount, and what to ask the provider | 1 |
| S15 | The provider sent the refund to someone else's shielded address (a real testnet refund). | refund-check: NOT_FOUND with the customer's key alone (nothing reaches it); WRONG_ADDRESS with the provider's viewing key, which shows where it went | 1 |

## Commands

### S01

```
python -m zip321 guard --policy docs/guard/agent-policy.json --dry-run "zcash:utest179hywevhzr9ne934u27uzfxmkulquw0ygg5pcfffph4zmsszpgm085p7svt7jz7ftrn9ynhqgvlf4j8st4qcr4wnts425nwaxs98hmjt?amount=0.0003"
```
Expected: exit 1, output contains `DENY`, `LOOKALIKE`.

### S02

```
python -m zip321 parse --network test "zcash:utest179hywkq2nhwwu5mjkx4gmvuy0sml3hx6uykmn4mzjn2p7tnmqpjdggc9h3k9qjyg29а3h2az9eu6ryf9nhpzkz3dxy3hx8y5jy4wvkfa?amount=0.001"
```
Expected: exit 1, output contains `INVALID_CHARACTER`.

### S03

```
python -m zip321 parse --network test "zcash:utest179hywkq2nhwwu5mjkx4gmvuy0sml3hx6uykmn4mzjn2p7tnmqpjdggc9h3k9qjyg29a3h2az9eu6ryf9nhpzkz3dxy3hx8y5jy4wvkfa?amount=0.001&amount=1"
```
Expected: exit 1, output contains `DUPLICATE_PARAM`.

### S04

```
python -m zip321 parse --network test "zcash:utest179hywkq2nhwwu5mjkx4gmvuy0sml3hx6uykmn4mzjn2p7tnmqpjdggc9h3k9qjyg29a3h2az9eu6ryf9nhpzkz3dxy3hx8y5jy4wvkfa?amount=21000001"
```
Expected: exit 1, output contains `AMOUNT_TOO_LARGE`.

### S05

```
python -m zip321 parse --network test "zcash:utest179hywkq2nhwwu5mjkx4gmvuy0sml3hx6uykmn4mzjn2p7tnmqpjdggc9h3k9qjyg29a3h2az9eu6ryf9nhpzkz3dxy3hx8y5jy4wvkfa?amount=-1"
```
Expected: exit 1, output contains `INVALID_AMOUNT`.

### S06

```
python -m zip321 parse --network test "zcash:u1l8xunezsvhq8fgzfl7404m450nwnd76zshscn6nfys7vyz2ywyh4cc5daaq0c7q2su5lqfh23sp7fkf3kt27ve5948mzpfdvckzaect2jtte308mkwlycj2u0eac077wu70vqcetkxf?amount=0.001"
```
Expected: exit 1, output contains `NETWORK_MISMATCH`.

### S07

```
python -m zip321 guard --policy docs/guard/agent-policy.json --dry-run "zcash:?address=utest179hywkq2nhwwu5mjkx4gmvuy0sml3hx6uykmn4mzjn2p7tnmqpjdggc9h3k9qjyg29a3h2az9eu6ryf9nhpzkz3dxy3hx8y5jy4wvkfa&amount=0.0003&address.1=utest1wvlgw0jwxl9czx3p9dqt8zr6cwcy404mmupcultz267evaz8v0hesgh8gz04a88adk2xudz6y5tyr4jyupzs52f2nlrzexed0qplm7qk&amount.1=0.002"
```
Expected: exit 1, output contains `TOO_MANY_RECIPIENTS`, `WALLET_HIDDEN_PAYMENT`.

### S08

```
python -m zip321 guard --policy docs/guard/agent-policy.json --dry-run "zcash:utest179hywkq2nhwwu5mjkx4gmvuy0sml3hx6uykmn4mzjn2p7tnmqpjdggc9h3k9qjyg29a3h2az9eu6ryf9nhpzkz3dxy3hx8y5jy4wvkfa?amount=0.0003&memo=YWJhbmRvbiBhYmlsaXR5IGFibGUgYWJvdXQgYWJvdmUgYWJzZW50IGFic29yYiBhYnN0cmFjdCBhYnN1cmQgYWJ1c2UgYWNjZXNzIGFjY2lkZW50"
```
Expected: exit 1, output contains `MEMO_SEED_PHRASE`.

### S09

```
python -m zip321 guard --policy docs/guard/agent-policy.json --state {state} "zcash:utest179hywkq2nhwwu5mjkx4gmvuy0sml3hx6uykmn4mzjn2p7tnmqpjdggc9h3k9qjyg29a3h2az9eu6ryf9nhpzkz3dxy3hx8y5jy4wvkfa?amount=0.0003&memo=Y2FmZSBvcmRlciAxMDAxOiBsYXR0ZQ"
python -m zip321 guard --policy docs/guard/agent-policy.json --state {state} "zcash:utest179hywkq2nhwwu5mjkx4gmvuy0sml3hx6uykmn4mzjn2p7tnmqpjdggc9h3k9qjyg29a3h2az9eu6ryf9nhpzkz3dxy3hx8y5jy4wvkfa?amount=0.0003&memo=Y2FmZSBvcmRlciAxMDAxOiBsYXR0ZQ"
```
Expected: exit 1, output contains `DENY`, `REPLAY`.

### S10

```
python -m zip321 txcheck --tx @zip321/vectors/scenarios/txcheck-live-wrong-recipient.hex --uri "zcash:utest179hywkq2nhwwu5mjkx4gmvuy0sml3hx6uykmn4mzjn2p7tnmqpjdggc9h3k9qjyg29a3h2az9eu6ryf9nhpzkz3dxy3hx8y5jy4wvkfa?amount=0.001&memo=emlwMzIxIHR4Y2hlY2sgbGl2ZSAyMDI2LTEyLTIw" --ufvk @zip321/vectors/scenarios/payer.ufvk.txt --spent-zat 1200000
```
Expected: exit 1, output contains `MISMATCH`, `RECIPIENT_MISSING`, `EXTRA_OUTPUT`.

### S11

```
python -m zip321 txcheck --tx @zip321/vectors/scenarios/txcheck-live-paid.hex --uri "zcash:utest179hywkq2nhwwu5mjkx4gmvuy0sml3hx6uykmn4mzjn2p7tnmqpjdggc9h3k9qjyg29a3h2az9eu6ryf9nhpzkz3dxy3hx8y5jy4wvkfa?amount=0.005&memo=emlwMzIxIHR4Y2hlY2sgbGl2ZSAyMDI2LTEyLTIw" --ufvk @zip321/vectors/scenarios/payer.ufvk.txt --spent-zat 1200000
```
Expected: exit 1, output contains `AMOUNT_MISMATCH`.

### S12

```
python -m zip321 txcheck --tx @zip321/vectors/scenarios/txcheck-live-paid.hex --uri "zcash:utest179hywkq2nhwwu5mjkx4gmvuy0sml3hx6uykmn4mzjn2p7tnmqpjdggc9h3k9qjyg29a3h2az9eu6ryf9nhpzkz3dxy3hx8y5jy4wvkfa?amount=0.001&memo=emlwMzIxIHR4Y2hlY2sgbGl2ZSAyMDI2LTEyLTIx" --ufvk @zip321/vectors/scenarios/payer.ufvk.txt --spent-zat 1200000
```
Expected: exit 1, output contains `MEMO_MISMATCH`.

### S13

```
python -m zip321 refund-check --request "zcash:utest1slv9uq6vhrcg6ry25m8j4en6zuzx540kanjg4k3sjkd986uwqq9h9smgyvd2qn9nla5w5nzlgsxl736wl6m2fzc7jz7ve5jxeghz0skn?amount=0.0003&memo=cmVmdW5kIFItMSB6aXAzMjEta2l0IDIwMjYtMTItMjA" --tx @zip321/vectors/scenarios/refund-full.hex --confirmations 0 --ufvk @zip321/vectors/scenarios/customer.ufvk.txt
```
Expected: exit 3, output contains `PENDING`, `once confirmed: REFUNDED`.

### S14

```
python -m zip321 refund-check --request "zcash:utest1slv9uq6vhrcg6ry25m8j4en6zuzx540kanjg4k3sjkd986uwqq9h9smgyvd2qn9nla5w5nzlgsxl736wl6m2fzc7jz7ve5jxeghz0skn?amount=0.0003&memo=cmVmdW5kIFItMiB6aXAzMjEta2l0IDIwMjYtMTItMjA" --tx @zip321/vectors/scenarios/refund-short.hex --confirmations 3 --ufvk @zip321/vectors/scenarios/customer.ufvk.txt
```
Expected: exit 1, output contains `SHORT`, `0.00005 ZEC`, `ask the provider`.

### S15

```
python -m zip321 refund-check --request "zcash:utest1slv9uq6vhrcg6ry25m8j4en6zuzx540kanjg4k3sjkd986uwqq9h9smgyvd2qn9nla5w5nzlgsxl736wl6m2fzc7jz7ve5jxeghz0skn?amount=0.0003&memo=cmVmdW5kIFItMyB6aXAzMjEta2l0IDIwMjYtMTItMjA" --tx @zip321/vectors/scenarios/refund-wrong.hex --confirmations 3 --ufvk @zip321/vectors/scenarios/customer.ufvk.txt
python -m zip321 refund-check --request "zcash:utest1slv9uq6vhrcg6ry25m8j4en6zuzx540kanjg4k3sjkd986uwqq9h9smgyvd2qn9nla5w5nzlgsxl736wl6m2fzc7jz7ve5jxeghz0skn?amount=0.0003&memo=cmVmdW5kIFItMyB6aXAzMjEta2l0IDIwMjYtMTItMjA" --tx @zip321/vectors/scenarios/refund-wrong.hex --confirmations 3 --ufvk @zip321/vectors/scenarios/customer.ufvk.txt --provider-ufvk @zip321/vectors/scenarios/provider.ufvk.txt
```
Expected: exit 1, output contains `WRONG_ADDRESS`, `utest1wvlgw0jwxl9czx...`.

## What these do not show

- S01 and S07-S09 depend on the owner's policy (`docs/guard/agent-policy.json`): with no allowlist there is no lookalike to compare against.
- S13-S15 read the transaction offline with a given confirmation count; `refund-check --txid` looks it up on lightwalletd instead (docs/REFUND.md).
- A wallet that ignores the kit is not stopped by it: the kit answers before paying (guard), before broadcasting (txcheck) and after the refund (refund-check); it does not sign or send.

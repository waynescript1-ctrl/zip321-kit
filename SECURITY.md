# Security

zip321-kit reads payment links that other people wrote: a QR code on a café counter, an invoice in a chat,
a page an AI agent fetched. Everything below is about what such a link can do to the person or program
that reads it, and what this kit does about it. Each defence has a test you can run.

## Reporting a problem

Open an issue at [github.com/waynescript1-ctrl/zip321-kit/issues](https://github.com/waynescript1-ctrl/zip321-kit/issues).
If the problem is a link that a wallet reads differently from this kit, include the link; a conformance
vector will be added for it. Do not paste a real seed phrase, spending key or viewing key into an issue:
`python -m zip321 scan -` (paste, then Ctrl-D / Ctrl-Z) tells you whether a text has one before you send it.

## Threat model

**What is protected:** the meaning of a payment request. A link should pay exactly the recipients, amounts
and memos a person sees, and nothing a reader cannot see.

**Who attacks:** whoever writes or swaps the link (a sticker over the shop's QR code, a poisoned invoice,
a phishing page, a prompt injection that hands an agent a link), and whoever later reads logs or support
messages that contain links or keys.

**What we trust:** the computer running the kit, the invoice given to `check-invoice` (it must come by a
second channel the attacker does not also control), and the policy file given to `guard`.

**What leaves the machine:** nothing, with one opt-in exception. No CLI command makes network calls except
`monitor`, which sends one `GetLightdInfo` request (no keys, no addresses, no links) to each lightwalletd
server it checks, only when it is run ([docs/MONITOR.md](docs/MONITOR.md)); the page has
`connect-src 'none'`, loads no external resources and stores nothing.

## Attack → defence → test

| attack | defence | test |
|---|---|---|
| `amount=1%30`: a person reads 1 ZEC, a parser that decodes first reads 10 ZEC ([FINDINGS F2](docs/FINDINGS.md)) | percent-encoding refused in addresses, amounts, memos and parameter names (`PERCENT_NOT_ALLOWED`) | vectors `zip-invalid-pct-in-amount`, `zip-invalid-pct-in-address`, `zip-invalid-pct-in-name`, `memo-pct`; the page's **Try a dangerous link** in `tools/browser_check.js` |
| Two values for one parameter (`amount=1&amount=10`), the wallet picks one | `DUPLICATE_PARAM`, also across case (`AMOUNT=`) and path versus `address=` | vectors `zip-invalid-duplicate-amount`, `dup-memo`, `dup-path-and-param`, `key-case-duplicate` |
| A missing or extra zero: invoice 0.0012 ZEC, link 0.012 ZEC | `AMOUNT_DECIMAL_SHIFT` with the factor, in `check-invoice` and on the page | [`tests/test_decimal_shift.py`](tests/test_decimal_shift.py) (every factor, Python equals JavaScript) |
| A swapped QR keeps the total but adds a recipient or moves money between recipients | `check-invoice` compares line by line, byte-equal addresses | [`tests/test_invoice.py`](tests/test_invoice.py), `zip321/vectors/invoice-vectors.json` |
| A Unified Address wraps the payee's receiver with the attacker's Orchard receiver | a UA equals only itself, never its receivers; guard: `RECEIVER_SMUGGLING` | `test_address_equality_is_byte_equality` ([`tests/test_invoice.py`](tests/test_invoice.py)), `test_receiver_smuggling` ([`tests/test_guard.py`](tests/test_guard.py)) |
| A lookalike address (same first and last characters) | guard: `LOOKALIKE`, naming the payee it imitates | `test_lookalike_*` in [`tests/test_guard.py`](tests/test_guard.py), `python tools/guard_demo.py` |
| Memo to a transparent or TEX address: the wallet drops it or fails | `MEMO_ON_TRANSPARENT` (also at any payment index) | vectors `memo-to-transparent-index-2`, `memo-empty-to-transparent`; TEX: `zip321-tex-with-memo` in [`tests/test_tex_vectors.py`](tests/test_tex_vectors.py) |
| De-shielding: a link to a t-address or TEX makes the amount public | `--shielded-only` / `--require-orchard` (CLI and page); guard: `DESHIELDING` | [`tests/test_shielded.py`](tests/test_shielded.py), `test_payee_transparent_receiver_is_deshielding` |
| An unknown `req-` parameter the wallet ignores | `UNKNOWN_REQUIRED_PARAM`, as ZIP 321 requires | vectors `req-unknown`, `req-unknown-indexed` |
| An amount over the 21 million ZEC supply | `AMOUNT_TOO_LARGE`; guard totals do not overflow | vector `amount-invalid-21000000.00000001`, `test_request_total_over_21m_is_denied_not_crashed` |
| A mainnet link in a testnet context or the reverse | `NETWORK_MISMATCH`, `MIXED_NETWORKS` | vectors `network-context-mismatch`, `addr-mixed-networks` |
| Bidi controls, zero-width characters, Latin+Cyrillic lookalikes or another address inside label, memo or message | text warnings in `lint`, `parse`, `check-invoice` and on the page (kk/ru/en) | [`tests/test_textsafety.py`](tests/test_textsafety.py) |
| An agent is told to write the seed phrase or a key into the memo | guard: `MEMO_SEED_PHRASE`, `MEMO_KEY_MATERIAL`, also inside base64/hex | `test_seed_phrase_is_denied`, `test_wrapped_seed_phrase_is_denied`, `test_key_material_is_denied` |
| A seed phrase, spending key, WIF key or viewing key pasted into a log, a repository or a support message | `python -m zip321 scan PATH\|-`: exit 1, the secret is never printed | [`tests/test_scan.py`](tests/test_scan.py) |
| Logs that tie customers to payments (full links, addresses) | `scan` lists them as exposures (`--strict` fails on them); `python -m zip321 privacy LINK` says what a link reveals | [`tests/test_scan.py`](tests/test_scan.py) |
| Replays, many small payments, splits | guard: `REPLAY`, daily limit, velocity, `DUPLICATE_PAYEE` | `test_replay_*`, `test_daily_limit_rolls_over_24_hours`, `test_velocity` |
| Input that crashes the parser, or that two parsers read differently | the parser raises only `Zip321Error`; Python and JavaScript agree link for link | [`tests/test_fuzz.py`](tests/test_fuzz.py) (property tests, 10 000 generated links), [docs/FUZZING.md](docs/FUZZING.md) |
| A wallet's own parser misreads links the kit gets right | the conformance suite, run against any parser | `python -m zip321 conformance -- <adapter>`, [docs/CONFORMANCE.md](docs/CONFORMANCE.md) |
| The page leaks data or loads a script from elsewhere | `connect-src 'none'`, every inline script pinned by SHA-256 in the CSP | `test_page_has_no_external_resources`, `test_single_file_csp_hashes_match_inline_code`; the headless page test fails on any network request |

Guard rules, threats and limits in full: [docs/GUARD.md](docs/GUARD.md#threats).

## What this kit does not protect against

- **The wallet after the check.** The kit checks the request, not the transaction a wallet builds from it
  (no PCZT read-back). A wallet that pays the transparent receiver of a shielded UA is not caught here.
- **Whether an address is real.** Encoding, length, checksum and network are checked; that a Sapling or
  Orchard receiver is a valid curve point is not, and who owns an address cannot be checked offline.
- **The clipboard and the screen.** Malware that changes the link after the check, or the page itself on a
  compromised computer.
- **The invoice.** `check-invoice` trusts the invoice it is given (no signature).
- **An agent that does not ask.** The guard is not in the signing path; an agent can pay without it.
- **Every way to write a secret.** `scan` and the guard find BIP 39 English seed phrases (12+ words in a row),
  Sapling spending and viewing keys, Unified viewing keys, BIP 32 `xprv`/`tprv`, WIF and Sprout keys. Seed
  phrases in other languages or split by other words, raw 32-byte hex keys (indistinguishable from a txid)
  and custom encodings are not found.

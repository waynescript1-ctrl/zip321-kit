# Findings in the Zcash ecosystem, and what was done about each

Every finding below was made with this kit's vectors, its fuzzing or its decoder, on 19 Dec 2026 (F11 on 20 Dec). Each one
has: where it is, how it was found, how to reproduce it, why it matters, what was done, and its status.
"Status" is only what is true now; nothing here is reported as merged unless it is.

| # | Where | Finding | Impact | What was done | Status |
|---|---|---|---|---|---|
| F1 | ZIP 321 text (zcash/zips) | the multi-asset example's second `req-asset` is 99 characters (74 bytes) and decodes to 198 800 units instead of the 250 000 the text says | implementers copying the example get a malformed value; conformance suites built from it fail | decoded it, wrote the corrected value (100 characters, 75 bytes), kept both as vectors (`zip-valid-assets-fixed`) | fix proposed: [zcash/zips#1604](https://github.com/zcash/zips/pull/1604), open |
| F2 | Unstoppable Wallet Android, `AddressUriParser` | `amount=1%30` is read as **10 ZEC**: the parser works on the percent-decoded URI | a link that reads "1" to a person asks the wallet for 10; ZIP 321 allows percent-encoding only in `qchar` values (label, message, unknown parameters) | found by fuzzing ([FUZZING.md](FUZZING.md)); fix: check the raw query, refuse `%` in names, `address`, `amount` and `memo`; unit test `percentEncoding_isRejectedInNamesAddressesAmountsAndMemos` | fix added to [horizontalsystems/unstoppable-wallet-android#10080](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10080), open |
| F3 | Unstoppable Wallet Android | ZIP 321 memo, label and message of `zcash:` links were not read; a repeated parameter (`amount=1&amount=100`) was accepted | the payer did not see the memo the payee asked for; an ambiguous amount was paid | read the fields, refuse repeated parameters and memos to transparent addresses; tests | [#10080](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10080), open, review in progress |
| F4 | Unstoppable Wallet Android | an unused Zcash memo decoder | dead code next to the payment path | removed | [#10081](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10081), approved by the automated reviewer |
| F5 | Unstoppable Wallet Android | 47 of 147 vectors disagree (17 break a MUST of ZIP 321, 10 are our stricter reading; [split](CONFORMANCE.md#mismatches-by-what-zip-321-says)), among them: `zcash://…` accepted, a request with no address accepted, `address.=` / `amount.x=` accepted, non-canonical memo `SGl` accepted, binary memos refused | lenient parsing lets a malformed link through; strict UTF-8 refuses valid binary memos | listed vector by vector in [CONFORMANCE.md](CONFORMANCE.md#unstoppable-wallet-addressuriparser-100147) | F2 and F3 fixed in #10080; the rest documented, not yet proposed |
| F6 | `zip321` crate 0.11.0 (librustzcash) | 15 of 147 disagree, 3 of them break a MUST (`zcash:` and two bad `%` escapes), 9 are our stricter reading ([split](CONFORMANCE.md#mismatches-by-what-zip-321-says)): `label=%ZZ` accepted, empty requests `zcash:` and `zcash:?` accepted as 0 payments, `zcash:` scheme matched case-sensitively, an empty `&&` and a valueless optional parameter refused | the reference library used by wallets accepts malformed labels and empty requests | listed in [CONFORMANCE.md](CONFORMANCE.md#zip321-crate-0110-rust-132147) with the ZIP rule for each | documented; an issue to librustzcash is not filed yet |
| F7 | npm `zcash-zip321` 0.1.1 | 2 of 147, both our stricter reading, no MUST broken: zero transparent amount refused; ZIP 316 revision 2 `tu` addresses unknown | minor; the second is a draft revision | [CONFORMANCE.md](CONFORMANCE.md) | documented |
| F8 | npm `@z-labs/zip321` 0.1.1 | 83 of 147: grammar only, no address checks, 61 invalid links accepted; 39 mismatches break a MUST ([split](CONFORMANCE.md#mismatches-by-what-zip-321-says)) | a site using it to validate links lets malformed ones through | [CONFORMANCE.md](CONFORMANCE.md) | documented |
| F9 | this kit | fuzzing found two of our own bugs: the builder refused what the parser returned, and the Python and JS parsers disagreed on one error | our own output was not round-trip safe | fixed, with property tests that keep it so | fixed in this repository |
| F10 | ZIP 321 text | open questions the text does not settle: zero-valued transparent amounts, case of parameter names, empty requests | parsers legitimately disagree | written down with each parser's behaviour ([CONFORMANCE.md](CONFORMANCE.md)) | candidates for a clarifying ZIP change; not filed |
| F11 | create-zcash-app SDK `@zcash-app/sdk` 0.1.0-alpha.12 (npm) | 36 of 147: `parsePaymentRequest` reads `amount=1%30` as **10 ZEC**, takes the first of two amounts, accepts memos to transparent addresses and unknown `req-`, drops all but one recipient; `buildPaymentRequest` writes a label's space as `+` and builds amounts over 21 million ZEC | an app scaffolded with it shows or pays a different amount than the link says | adapter and raw outcomes in `tools/conformance/` ([CONFORMANCE.md](CONFORMANCE.md#create-zcash-app-sdk-zcash-appsdk-010-alpha12-npm-36147)) | found 20 Dec 2026, not yet reported upstream |

## How to reproduce

```bash
python -m pytest -q                                   # our parsers, all 147 vectors
python -m zip321 lint "zcash:tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU?amount=1%30"
```

The adapters for the other parsers and their raw results are in
[`tools/conformance/`](../tools/conformance/); each needs its own toolchain (Rust, Node, JDK), see
[CONFORMANCE.md](CONFORMANCE.md).

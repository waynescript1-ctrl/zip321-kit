# Conformance against real parsers

The 147 vectors in `zip321/vectors/zip321-vectors.json` were run against six
ZIP 321 parsers that this project did not write, plus our own two, plus the two
older `zip321` crate builds linked by the Kotlin and Swift wallet SDKs. Every number
below comes from an actual run on 2026-12-19 (create-zcash-app's SDK, org.zecdev:zip321 and the older crates: 2026-12-20) (Windows 11, Python 3.13.5,
Node 20.19.5, Rust 1.99 stable, JDK 25). The raw outcome of every vector, with
the parser's own output, is in [`tools/conformance/results/`](../tools/conformance/results/).

All 147 vectors run, including the two with the ZIP's placeholder addresses
(adapters get `ZIP321_SKIP_ADDRESS_CHECK=1` for those; parsers that cannot turn
address checks off simply see an invalid address).

## Parsers

| parser | version | how it runs | address checks |
|---|---|---|---|
| zip321-kit (Python) | this repo | built in | yes |
| zip321-kit `web/zip321.js` | this repo | `adapters/node_adapter.js` | yes |
| [`zip321`](https://crates.io/crates/zip321) crate (librustzcash) | 0.11.0, with `zcash_address` 0.15.1 | [`tools/conformance/rust`](../tools/conformance/rust) calls `TransactionRequest::from_uri` | yes (no network parameter) |
| Unstoppable Wallet Android `AddressUriParser` | fork checkout, branch `kazakhstan-edition` at `13327a9`, `AddressUriParser.kt` sha256 `8a90d5e376db1341…` | [`tools/conformance/kotlin-uw`](../tools/conformance/kotlin-uw): the wallet's `AddressUriParser.kt` and `ZcashRequestUri.kt` compiled **unmodified**, with small stubs for app plumbing they import | no (the wallet validates addresses later, in another layer) |
| [`zcash-zip321`](https://www.npmjs.com/package/zcash-zip321) (npm) | 0.1.1 | [`tools/conformance/js/zcash_zip321_adapter.mjs`](../tools/conformance/js/zcash_zip321_adapter.mjs) | yes |
| [`@z-labs/zip321`](https://www.npmjs.com/package/@z-labs/zip321) (npm) | 0.1.1 | [`tools/conformance/js/zlabs_zip321_adapter.mjs`](../tools/conformance/js/zlabs_zip321_adapter.mjs) | no (grammar only) |
| [`org.zecdev:zip321`](https://central.sonatype.com/artifact/org.zecdev/zip321) ([zcash-kotlin-payment-uri](https://github.com/zecdev/zcash-kotlin-payment-uri)), the parser **Zodl Android** calls (`Zip321ParseUriValidationUseCase`, `ZIP_321_VERSION=1.0.2` at zodl-android `7547d8a`) | 1.0.2 from Maven Central, jar sha256 `ce2568ce4ae04a68…`, run 2026-12-20 | [`tools/conformance/kotlin-zecdev`](../tools/conformance/kotlin-zecdev): `ZIP321.request(uri, context, null)`, the app's call without the app's validator | prefix and length only (the app adds the SDK's address check, not run here) |
| `zip321` crate in the **Kotlin SDK** (`zcash-android-wallet-sdk` `a95780a`, `backend-lib/Cargo.lock`), which `proposeTransferFromUri` uses | 0.9.0 with `zcash_address` 0.13.0, `zcash_protocol` 0.10.5 (the SDK's lock), run 2026-12-20 | [`tools/conformance/rust-0.9`](../tools/conformance/rust-0.9) | yes |
| `zip321` crate in the **Swift SDK** (`zcash-swift-wallet-sdk` `ebd0add`, `Cargo.lock`), which `zcashlc_propose_transfer_from_uri` uses | 0.9.0-rc.1 at librustzcash `13ce6c4` (the SDK's lock), run 2026-12-20 | [`tools/conformance/rust-swift-sdk`](../tools/conformance/rust-swift-sdk) | yes |
| [create-zcash-app](https://forum.zcashcommunity.com/t/create-zcash-app-zcash-builders-from-first-command-to-shielded-payment/59704) SDK [`@zcash-app/sdk`](https://www.npmjs.com/package/@zcash-app/sdk) (npm, Apache-2.0), `parsePaymentRequest` | 0.1.0-alpha.12, run 2026-12-20 | [`tools/conformance/js/cza_sdk_adapter.mjs`](../tools/conformance/js/cza_sdk_adapter.mjs) | no; one payment only, no `message` |

npm was searched for `zip321`, `zip-321`, `zcash uri`, `zcash payment`. Two
packages parse `zcash:` URIs and were run. `zcash-zip321-alpha` (Rust bindings,
alpha) and `zip321-uri` (empty placeholder) were not.

Reference column: [zcash-devtool](https://github.com/zcash/zcash-devtool) at
commit `8bb1378`, `zcash-devtool inspect "<uri>"`, re-run with
`python tools/devtool_compare.py`. It scores **132/147 on exactly the same 15
vectors** as the `zip321` crate column below (it uses the same crate version),
so every verdict in that column is confirmed by a second program written by the
Zcash developers. Details in [DEVTOOL.md](DEVTOOL.md).

## Results

Pass = valid vector accepted with the expected payment fields, or invalid vector
rejected. Error codes are not compared (each parser names errors differently).
A vector can have several tags, so the group rows overlap.

| vector group | n | zip321-kit (Python) | zip321-kit web/zip321.js | zip321 crate 0.11.0 (Rust) | Unstoppable Wallet AddressUriParser (fork at `13327a9`, before the fix) | Unstoppable KZ fork at `56ff1d4a5` (after the fix) ¹ | zcash-zip321 0.1.1 (npm) | @z-labs/zip321 0.1.1 (npm) | create-zcash-app SDK 0.1.0-alpha.12 (npm) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| all | 147 | **147/147** | **147/147** | 132/147 | 100/147 | **127/147** | 145/147 | 83/147 | 36/147 |
| zip-321-example | 14 | **14/14** | **14/14** | 13/14 | 8/14 | 12/14 | **14/14** | 5/14 | 1/14 |
| unstoppable-pr | 56 | **56/56** | **56/56** | 53/56 | 48/56 | 54/56 | **56/56** | 35/56 | 5/56 |
| syntax | 11 | **11/11** | **11/11** | 7/11 | 3/11 | **11/11** | **11/11** | 5/11 | 4/11 |
| text | 11 | **11/11** | **11/11** | 9/11 | 9/11 | **11/11** | **11/11** | 8/11 | 4/11 |
| amount | 24 | **24/24** | **24/24** | 23/24 | **24/24** | **24/24** | 23/24 | 22/24 | 11/24 |
| memo | 22 | **22/22** | **22/22** | **22/22** | 17/22 | 19/22 | **22/22** | 10/22 | 2/22 |
| multi | 10 | **10/10** | **10/10** | 9/10 | 4/10 | 7/10 | **10/10** | 7/10 | 0/10 |
| address | 27 | **27/27** | **27/27** | 24/27 | 12/27 | 15/27 | 26/27 | 11/27 | 11/27 |
| unified | 11 | **11/11** | **11/11** | **11/11** | 4/11 | 4/11 | 10/11 | 4/11 | 4/11 |
| asset | 7 | **7/7** | **7/7** | 6/7 | 6/7 | 6/7 | **7/7** | 2/7 | 1/7 |
| abnf-case | 2 | **2/2** | **2/2** | 0/2 | 0/2 | **2/2** | **2/2** | 0/2 | 0/2 |
| network-context | 2 | **2/2** | **2/2** | 1/2 | 1/2 | 1/2 | **2/2** | 1/2 | 1/2 |
| zip316-rev2 | 3 | **3/3** | **3/3** | **3/3** | 1/3 | 1/3 | 2/3 | 1/3 | 1/3 |
| *valid vectors accepted* | 45 | 45/45 | 45/45 | 37/45 | 34/45 | 37/45 | 43/45 | 42/45 | 35/45 |
| *invalid vectors rejected* | 102 | 102/102 | 102/102 | 95/102 | 66/102 | 90/102 | 102/102 | 41/102 | 1/102 |

¹ Not run by this repository: the per-vector outcome of the fork comes from the fork's own JVM test
(`Zip321ConformanceTest` on branch `kazakhstan-edition` at `56ff1d4a5` of
[unstoppable-kazakhstan](https://github.com/waynescript1-ctrl/unstoppable-kazakhstan)), which runs this same
vector file (same SHA-256) through the wallet's `AddressUriParser` and names every vector that does not agree.
Those names are copied to [`tools/conformance/fork/unstoppable-kz-56ff1d4a5.json`](../tools/conformance/fork/unstoppable-kz-56ff1d4a5.json);
`tests/test_fork_conformance.py` derives this column and the MUST count below from them.

Our own two parsers pass by construction (the vectors were written with them);
they are in the table as the reference column, not as a result.

**A "fail" above is not always a bug in the other parser.** Some vectors encode
our own stricter reading of points the ZIP 321 text does not settle. The next
section sorts every mismatch by what the ZIP text says.

## Mismatches by what ZIP 321 says

Every vector some parser failed has one of three kinds
([`tools/conformance/split.py`](../tools/conformance/split.py) holds the
classification and prints these tables;
`tests/test_conformance_split.py` fails if a recorded mismatch is left out):

- **breaks the spec (MUST)**: the parser accepted what a MUST / MUST NOT of
  ZIP 321 forbids, or what its grammar does not produce ("Purported ZIP 321 URIs
  that cannot be parsed according to the above grammar MUST NOT be accepted");
- **misses a SHOULD / refuses an allowed URI**: no MUST is broken, but a check
  the ZIP recommends is skipped (address validity, network) or a URI the grammar
  allows is refused;
- **our stricter reading**: the vector decides something the ZIP text does not.
  A parser that "fails" these is not wrong by the ZIP.

Quotations are from `zips/zip-0321.rst` on the `main` branch of
github.com/zcash/zips, read on 2026-12-19.

| parser | passed | breaks the spec (MUST) | misses a SHOULD / refuses an allowed URI | our stricter reading |
|---|---:|---:|---:|---:|
| Unstoppable Wallet AddressUriParser (fork at `13327a9`, before the fix) | 100/147 | 17 | 20 | 10 |
| Unstoppable KZ fork at `56ff1d4a5` (after the fix) ¹ | 127/147 | **0** | 16 | 4 |
| @z-labs/zip321 0.1.1 (npm) | 83/147 | 39 | 15 | 10 |
| zcash-devtool inspect @8bb1378 | 132/147 | 3 | 3 | 9 |
| zcash-zip321 0.1.1 (npm) | 145/147 | 0 | 0 | 2 |
| zip321 crate 0.11.0 (Rust) | 132/147 | 3 | 3 | 9 |
| zip321 crate 0.9.0 (Kotlin SDK's Rust backend) | 130/147 | 4 | 3 | 10 |
| zip321 crate 0.9.0-rc.1 (Swift SDK's Rust backend) | 130/147 | 4 | 3 | 10 |
| `org.zecdev:zip321` 1.0.2 (Zodl Android's parser) | 115/147 | 11 | 12 | 9 |
| zip321-kit (Python) | 147/147 | 0 | 0 | 0 |
| zip321-kit web/zip321.js | 147/147 | 0 | 0 | 0 |
| create-zcash-app `@zcash-app/sdk` 0.1.0-alpha.12 (npm) | 36/147 | 76 | 22 | 13 |

### breaks the spec (MUST)

| rule (ZIP 321 text) | vectors | failed by |
|---|---|---|
| "Purported ZIP 321 URIs that cannot be parsed according to the above grammar MUST NOT be accepted." | `asset-valueless`, `empty-request`, `fragment`, `index-empty`, `index-five-digits`, `index-negative`, `index-nonnumeric`, `label-bad-escape`, `label-equals`, `label-slash`, `label-space`, `label-truncated-escape`, `name-starts-digit`, `name-underscore`, `path-bad-char`, `valueless-address`, `valueless-amount`, `valueless-amount.1`, `valueless-label`, `valueless-memo`, `valueless-message`, `zip-invalid-authority`, `zip-invalid-index-zero` | @z-labs/zip321 0.1.1 (npm); Unstoppable Wallet AddressUriParser; create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm); org.zecdev:zip321 1.0.2 (Kotlin, Zodl Android); zcash-devtool inspect @8bb1378; zip321 crate 0.11.0 (Rust); zip321 crate 0.9.0 (Rust, Android SDK backend); zip321 crate 0.9.0-rc.1 (Rust, Swift SDK backend) |
| "this grammar does not allow percent encoding outside the productions that use `qchar`" (+ the grammar MUST NOT) | `memo-pct`, `zip-invalid-pct-in-address`, `zip-invalid-pct-in-amount`, `zip-invalid-pct-in-name` | @z-labs/zip321 0.1.1 (npm); Unstoppable Wallet AddressUriParser; create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm) |
| "If there are any non-address parameters having a given `paramindex`, then the URI MUST contain an address parameter having that `paramindex`." | `amount-only`, `empty-address-1`, `empty-address-param`, `unknown-only`, `unknown-optional-needs-address`, `zip-invalid-missing-address-0`, `zip-invalid-missing-address-1` | @z-labs/zip321 0.1.1 (npm); Unstoppable Wallet AddressUriParser; create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm) |
| "A `paramindex` MUST NOT have leading zero(s)." | `index-leading-zero` | @z-labs/zip321 0.1.1 (npm); create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm) |
| "The amount MUST NOT be greater than 21000000 ZEC" | `amount-invalid-21000000.00000001`, `amount-invalid-99999999999` | @z-labs/zip321 0.1.1 (npm); create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm) |
| "The decoded memo contents MUST NOT exceed 512 bytes" | `memo-513` | @z-labs/zip321 0.1.1 (npm); create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm) |
| "Parsers MUST consider the entire URI invalid if the address associated with the same `paramindex` does not permit the use of memos (i.e. it is a transparent address)." | `memo-empty-to-transparent`, `memo-to-t1`, `memo-to-t2`, `memo-to-t3`, `memo-to-tex`, `memo-to-textest`, `memo-to-tm`, `memo-to-transparent-index-2` | @z-labs/zip321 0.1.1 (npm); create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm) |
| "If a parser does not recognize any variables which are prefixed with a `req-`, it MUST consider the entire URI invalid." | `req-unknown`, `req-unknown-indexed`, `req-unknown-valueless` | @z-labs/zip321 0.1.1 (npm); create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm) |
| "Sprout addresses MUST NOT be supported in payment requests." | `addr-sprout` | @z-labs/zip321 0.1.1 (npm); Unstoppable Wallet AddressUriParser; create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm); zip321 crate 0.9.0 (Rust, Android SDK backend); zip321 crate 0.9.0-rc.1 (Rust, Swift SDK backend) |
| "a payment request for a Custom Asset MUST use a Unified Address that encodes at least one Orchard receiver." | `asset-sapling`, `asset-ua-no-orchard`, `zip-invalid-asset-sapling` | @z-labs/zip321 0.1.1 (npm); create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm) |
| "A URI containing both an `amount` parameter and a `req-asset` parameter at the same `paramindex` MUST be rejected." | `asset-with-amount` | @z-labs/zip321 0.1.1 (npm); create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm) |
| "There MUST NOT be more than one occurrence of a given parameter and paramindex." | `dup-address-1`, `dup-label`, `dup-memo`, `dup-path-and-param`, `unknown-duplicate`, `zip-invalid-duplicate-amount`, `zip-invalid-duplicate-amount-1` | create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm) |
| "both the whole number and the decimal fraction MUST be nonempty. No other separators ... are permitted." (and the grammar: digits only, no sign or exponent) | `amount-invalid-+1`, `amount-invalid--1`, `amount-invalid-.5`, `amount-invalid-0x10`, `amount-invalid-1.2.3`, `amount-invalid-1e3`, `amount-invalid-50,00`, `amount-invalid-50,000.00`, `amount-invalid-50.`, `amount-invalid-empty` | create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm); org.zecdev:zip321 1.0.2 (Kotlin, Zodl Android) |
| "There MUST NOT be more than 8 digits in the decimal fraction." | `amount-invalid-0.123456789` | create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm) |
| memo is base64url "with padding omitted. Implementations MUST NOT accept the characters +, /, and =." | `memo-padded`, `memo-padded-2`, `memo-plus`, `memo-slash` | create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm); org.zecdev:zip321 1.0.2 (Kotlin, Zodl Android) |

### misses a SHOULD / refuses an allowed URI

| rule (ZIP 321 text) | vectors | failed by |
|---|---|---|
| grammar: `+` is a `qchar`, a literal character; ZIP 321 has no form encoding, so reading it as a space changes the label the payer sees | `label-plus-literal` | create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm) |
| "Implementations SHOULD check that each instance of `zcashaddress` is a valid string encoding of an address" (for UAs ZIP 316's own rules then apply) | `addr-btc`, `addr-garbage`, `addr-sapling-bech32m`, `addr-sapling-mixedcase`, `addr-t1-checksum`, `addr-ua-checksum`, `addr-ua-descending`, `addr-ua-p2pkh-and-p2sh`, `addr-ua-transparent-only`, `addr-ua-wrong-padding`, `addr-zs-checksum` | @z-labs/zip321 0.1.1 (npm); Unstoppable Wallet AddressUriParser; create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm); org.zecdev:zip321 1.0.2 (Kotlin, Zodl Android) |
| "If the context of whether the payment URI is intended for Testnet or Mainnet is available, then each address SHOULD be checked to be for the correct network." | `network-context-mismatch` | @z-labs/zip321 0.1.1 (npm); Unstoppable Wallet AddressUriParser; create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm); zcash-devtool inspect @8bb1378; zip321 crate 0.11.0 (Rust); zip321 crate 0.9.0 (Rust, Android SDK backend); zip321 crate 0.9.0-rc.1 (Rust, Swift SDK backend) |
| "implementations MUST use the version value to determine how to decode the remainder": rejecting an unknown version or a short value follows from it, the ZIP does not say so in words | `asset-short`, `asset-version-1` | @z-labs/zip321 0.1.1 (npm); create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm) |
| grammar `otherparam = paramname [ paramindex ] [ "=" *qchar ]`, and unknown parameters "SHOULD be ignored": refused although allowed | `unknown-optional-valueless` | @z-labs/zip321 0.1.1 (npm); Unstoppable Wallet AddressUriParser; zcash-devtool inspect @8bb1378; zip321 crate 0.11.0 (Rust); zip321 crate 0.9.0 (Rust, Android SDK backend); zip321 crate 0.9.0-rc.1 (Rust, Swift SDK backend) |
| grammar `zcashparam = [ ... ]` (every alternative optional), so `&&` and a bare `?` parse: refused although allowed | `empty-params-between`, `empty-query` | Unstoppable Wallet AddressUriParser; org.zecdev:zip321 1.0.2 (Kotlin, Zodl Android); zcash-devtool inspect @8bb1378; zip321 crate 0.11.0 (Rust); zip321 crate 0.9.0 (Rust, Android SDK backend); zip321 crate 0.9.0-rc.1 (Rust, Swift SDK backend) |
| "Implementations SHOULD construct a single transaction that pays all of the specified instances of `zcashaddress`." Refused on purpose by single-payment wallets; org.zecdev:zip321 refuses sparse indices (`TooManyPayments`) and returns payments in link order, not index order | `multi-order-free`, `multi-path-plus-indexed`, `multi-sparse-indices`, `zip-valid-two-recipients` | Unstoppable Wallet AddressUriParser; create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm); org.zecdev:zip321 1.0.2 (Kotlin, Zodl Android) |
| grammar `memoparam = "memo" [ paramindex ] "=" *base64url` allows an empty value (an empty memo); read as no memo | `memo-empty` | create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm); org.zecdev:zip321 1.0.2 (Kotlin, Zodl Android) |
| grammar `memoparam = "memo" [ paramindex ] "=" *base64url`, "Contents for the Zcash shielded memo field": no text requirement, a binary memo is allowed | `memo-512`, `memo-dash-underscore` | Unstoppable Wallet AddressUriParser; create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm) |

### our stricter reading

| rule (ZIP 321 text) | vectors | failed by |
|---|---|---|
| ZIP 321 is silent; we read its ABNF literals as case-insensitive (RFC 5234 §2.3) and the scheme as case-insensitive (RFC 3986 §3.1). A case-sensitive parser is also defensible (`AMOUNT` then parses as an unknown `otherparam`) | `key-case-duplicate`, `key-uppercase`, `scheme-uppercase` | @z-labs/zip321 0.1.1 (npm); Unstoppable Wallet AddressUriParser; create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm); org.zecdev:zip321 1.0.2 (Kotlin, Zodl Android); zcash-devtool inspect @8bb1378; zip321 crate 0.11.0 (Rust); zip321 crate 0.9.0 (Rust, Android SDK backend); zip321 crate 0.9.0-rc.1 (Rust, Swift SDK backend) |
| ZIP 321 is silent; we reject one request that pays both networks | `addr-mixed-networks` | @z-labs/zip321 0.1.1 (npm); create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm); zcash-devtool inspect @8bb1378; zip321 crate 0.11.0 (Rust); zip321 crate 0.9.0 (Rust, Android SDK backend); zip321 crate 0.9.0-rc.1 (Rust, Swift SDK backend) |
| ZIP 321 says only "base64url ... with padding omitted"; RFC 4648 §3.5 lets a decoder accept or reject non-zero pad bits. We reject (one memo, one encoding) | `memo-noncanonical` | @z-labs/zip321 0.1.1 (npm); Unstoppable Wallet AddressUriParser; create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm); org.zecdev:zip321 1.0.2 (Kotlin, Zodl Android) |
| the grammar allows `amount=0`; two other parsers refuse a zero transparent output (consensus). Open question | `amount-valid-0` | zcash-devtool inspect @8bb1378; zcash-zip321 0.1.1 (npm); zip321 crate 0.11.0 (Rust); zip321 crate 0.9.0 (Rust, Android SDK backend); zip321 crate 0.9.0-rc.1 (Rust, Swift SDK backend) |
| `zcash:?` parses; the ZIP describes a request "having one or more payments" but states no MUST for zero | `no-payments`, `no-payments-amps` | @z-labs/zip321 0.1.1 (npm); Unstoppable Wallet AddressUriParser; create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm); zcash-devtool inspect @8bb1378; zip321 crate 0.11.0 (Rust); zip321 crate 0.9.0 (Rust, Android SDK backend); zip321 crate 0.9.0-rc.1 (Rust, Swift SDK backend) |
| a base64url value of length 1 mod 4 decodes to no byte string; the ZIP does not say what to do, we refuse it | `memo-bad-length` | create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm) |
| ZIP 321 does not say labels are UTF-8; we reject bytes that are not | `label-bad-utf8` | Unstoppable Wallet AddressUriParser; create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm); org.zecdev:zip321 1.0.2 (Kotlin, Zodl Android) |
| ZIP 316 revision 2 is a draft | `addr-ua-rev2-tu-memo`, `addr-ua-rev2-tu-transparent`, `addr-ua-rev2-zu-transparent` | @z-labs/zip321 0.1.1 (npm); Unstoppable Wallet AddressUriParser; create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm); org.zecdev:zip321 1.0.2 (Kotlin, Zodl Android); zcash-zip321 0.1.1 (npm); zip321 crate 0.9.0 (Rust, Android SDK backend); zip321 crate 0.9.0-rc.1 (Rust, Swift SDK backend) |
| our erratum to the ZIP's own example (zips#1604, open): the published value is 99 characters, not 100 | `zip-valid-assets-as-published` | @z-labs/zip321 0.1.1 (npm); create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm) |
| the parser does not implement `req-asset`; rejecting it is what the `req-` MUST asks | `asset-ua-orchard`, `zip-valid-assets-fixed` | Unstoppable Wallet AddressUriParser; create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm); org.zecdev:zip321 1.0.2 (Kotlin, Zodl Android); zcash-devtool inspect @8bb1378; zip321 crate 0.11.0 (Rust); zip321 crate 0.9.0 (Rust, Android SDK backend); zip321 crate 0.9.0-rc.1 (Rust, Swift SDK backend) |
| an all-uppercase address (ZIP 173 allows it, for QR alphanumeric mode): the crate accepts it and returns it lower-cased; org.zecdev:zip321 refuses it | `addr-sapling-uppercase` | org.zecdev:zip321 1.0.2 (Kotlin, Zodl Android); zcash-devtool inspect @8bb1378; zip321 crate 0.11.0 (Rust); zip321 crate 0.9.0 (Rust, Android SDK backend); zip321 crate 0.9.0-rc.1 (Rust, Swift SDK backend) |
| a generic multi-scheme parser accepts `bitcoin:` by design; out of scope | `not-zcash` | Unstoppable Wallet AddressUriParser; create-zcash-app @zcash-app/sdk 0.1.0-alpha.12 (npm) |

So, counting only what the ZIP requires: the `zip321` crate breaks a MUST on
3 vectors (`zcash:` with nothing after it, and two malformed `%` escapes in a
label), `zcash-zip321` on none, Unstoppable Wallet's URI layer on 17 and
`@z-labs/zip321` on 39, and create-zcash-app's SDK on 76. Of Unstoppable's 20 in the middle column, 12 are address
and network checks the wallet does later in another layer.

**17 → 0 in Unstoppable KZ.** The 17 MUST violations above were found by these
vectors in the wallet's own parser; in our fork all 17 are now refused
(`Zip321Parser`, commit `667bbfdfd`; the list with the test for each is the fork's
[`docs/ZIP321_MUST.md`](https://github.com/waynescript1-ctrl/unstoppable-kazakhstan/blob/kazakhstan-edition/docs/ZIP321_MUST.md)).
At `56ff1d4a5` the fork agrees on 127 of 147 vectors; the other 20 break no MUST:
8 are refused on purpose (4 multi-payment links, 2 `req-asset`, 2 memos that are
not UTF-8 text), 11 are invalid only by their address, which the wallet checks
later on the Send screen, and 1 is a memo to a draft ZIP 316 revision 2 `tutest`
address.

## Mismatches, parser by parser

### `zip321` crate 0.11.0 (Rust): 132/147

Differences against the ZIP 321 text (MUST or SHOULD, see the section above):

| vector | URI (shortened) | crate did | vectors expect |
|---|---|---|---|
| `label-bad-escape` | `?label=%ZZ` | accepted, label = `%ZZ` | reject: `%` must be followed by two hex digits (RFC 3986 `pct-encoded`) |
| `label-truncated-escape` | `?label=ab%4` | accepted, label = `ab%4` | reject, same reason |
| `empty-request` | `zcash:` | accepted, 0 payments | reject: the grammar needs an address or `?` after `zcash:` |
| `network-context-mismatch` | mainnet address, wallet on testnet | accepted | reject; the crate's `from_uri` has no network argument, the caller must compare |
| `unknown-optional-valueless` | `?amount=1&flag` | `ParseError` | accept: ZIP 321 `otherparam` allows a name without `=value` |
| `empty-params-between` | `?amount=1&&message=hi` | `ParseError` | accept: the grammar allows an empty `zcashparam` between `&` |

Differences of interpretation or scope, not bugs:

| vector | crate did | why |
|---|---|---|
| `addr-mixed-networks` (`t1…` and `tm…` in one request) | accepted | our reading: one transaction cannot pay both networks; ZIP 321 says nothing |
| `amount-valid-0` (`t1…?amount=0`) | `ZeroValuedTransparentOutput` | the grammar allows `0`; the crate follows consensus (see "Open questions") |
| `no-payments` (`zcash:?`) | accepted, 0 payments | parses; we reject a request with no payment, the ZIP has no MUST for it |
| `scheme-uppercase` (`ZCASH:…`) | `ParseError` | the crate matches `zcash:` case-sensitively; RFC 3986 says schemes are case-insensitive |
| `key-uppercase` (`AMOUNT=1`) | accepted, amount ignored | names are case-sensitive in the crate; the vectors read ABNF literals as case-insensitive (tag `abnf-case`) |
| `key-case-duplicate` (`amount=1&Amount=2`) | accepted | same as above |
| `addr-sapling-uppercase` | accepted, address returned lowercase | the crate re-encodes the address; only the output form differs |
| `zip-valid-assets-fixed`, `asset-ua-orchard` | `ParseError` on `req-asset` | the crate does not implement `req-asset`, so rejecting the `req-` parameter is the correct ZIP 321 behaviour for it |

### Unstoppable Wallet `AddressUriParser`: 100/147 (before the fix)

Measured on the fork at `13327a9`, before `Zip321Parser`; for the fork after
the fix (127/147, no MUST broken) see "17 → 0 in Unstoppable KZ" above.

This is the generic parser the wallet uses for every scheme. Address
validation happens later in the wallet (asynchronously, per blockchain), so the
16 address-content vectors that it accepts show what reaches
that next layer, not necessarily what the user can pay. They are listed for
completeness:

`addr-sapling-mixedcase`, `addr-t1-checksum`, `addr-zs-checksum`, `addr-ua-checksum`,
`addr-sapling-bech32m`, `addr-sprout`, `addr-garbage`, `addr-btc`,
`addr-ua-transparent-only`, `addr-ua-p2pkh-and-p2sh`, `addr-ua-descending`,
`addr-ua-wrong-padding`, `addr-ua-rev2-tu-memo`, `addr-ua-rev2-zu-transparent`,
`network-context-mismatch`, `path-bad-char`.

Mismatches in the URI layer itself:

| vector | URI (shortened) | wallet did | vectors expect |
|---|---|---|---|
| `zip-valid-two-recipients`, `multi-sparse-indices`, `multi-order-free`, `multi-path-plus-indexed` | `address.1=…` | rejected | accept; the wallet rejects every multi-payment request on purpose (it can only pay one), which is safe but not full ZIP 321 |
| `memo-512` | memo starting `0xF6` (512 bytes) | rejected | accept: a binary (non-UTF-8) memo is valid ZIP 321 |
| `memo-dash-underscore` | `memo=-_-_` (bytes `fb ff bf`) | rejected | accept, same reason: the wallet only takes memos that decode as UTF-8 text |
| `memo-noncanonical` | `memo=SGl` (non-zero unused bits) | accepted | reject: one memo, one encoding |
| `memo-pct`, `zip-invalid-pct-in-amount`, `zip-invalid-pct-in-name`, `zip-invalid-pct-in-address` | `%xx` outside label/message | accepted (decoded: `amount=1%30` becomes 10 ZEC, found by [fuzzing](FUZZING.md)) | reject: percent-encoding is only allowed in `qchar` values |
| `zip-invalid-authority` | `zcash://tm…` | accepted | reject: ZIP 321 has no `//` |
| `empty-address-param` | `zcash:?address=&amount=1` | accepted | reject |
| `no-payments`, `amount-only`, `unknown-only` | no address at all | accepted | reject |
| `index-empty`, `index-nonnumeric`, `index-negative` | `address.=`, `amount.x=`, `amount.-1=` | accepted | reject |
| `name-starts-digit`, `name-underscore` | `1x=`, `a_b=` | accepted | reject |
| `label-bad-utf8` | `label=%FF` | accepted (replacement character) | reject |
| `label-slash`, `fragment` | `/` or `#` in the query | accepted | reject |
| `unknown-optional-valueless`, `empty-params-between` | `&flag`, `&&` | rejected | accept |
| `key-uppercase`, `key-case-duplicate` | `AMOUNT=1` | amount ignored / accepted | `abnf-case` interpretation |
| `zip-valid-assets-fixed`, `asset-ua-orchard` | `req-asset` | rejected | correct for a parser without `req-asset` |
| `not-zcash` | `bitcoin:…` | accepted | the generic parser accepts other schemes by design; out of scope |

The wallet passes every amount vector (24/24) and every transparent-memo vector,
which is what the two pull requests
([#10080](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10080),
[#10081](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10081))
fixed; the rest is a list of further fixes.

### `zcash-zip321` 0.1.1 (npm): 145/147

| vector | package did | vectors expect |
|---|---|---|
| `amount-valid-0` | `ZERO_TRANSPARENT_AMOUNT` | accept (see "Open questions") |
| `addr-ua-rev2-tu-transparent` | `INVALID_ADDRESS: unknown prefix "tutest"` | accept a ZIP 316 revision 2 (draft) `tu` address; the package implements revision 0/1 only |

### `@z-labs/zip321` 0.1.1 (npm): 83/147

The package parses the grammar and does not validate addresses, networks, memo
length or `req-` parameters. 64 mismatches; the full list with the package's
output is in `tools/conformance/results/z-labs-zip321-0-1-1-npm.json`. By kind:

- accepts unknown `req-` parameters (`req-unknown`, `req-unknown-indexed`) -
  ZIP 321 says such a request MUST be rejected;
- accepts memos for transparent addresses (8 vectors `memo-to-*`,
  `memo-empty-to-transparent`), memos over 512 bytes (`memo-513`) and
  non-canonical memos;
- accepts amounts over 21 000 000 ZEC (`amount-invalid-21000000.00000001`,
  `amount-invalid-99999999999`);
- accepts requests without a payment or without an address (`empty-request`,
  `no-payments`, `amount-only`, `zip-invalid-missing-address-0/1`, …), the index
  `.0` and leading zeros, empty addresses, `%xx` outside label/message,
  `zcash://`, invalid parameter names and unencoded ` `, `=`, `/` in values;
- accepts every invalid address vector (no address decoding) and every invalid
  `req-asset` vector;
- rejects `ZCASH:` and valueless unknown parameters (`&flag`).

### create-zcash-app SDK `@zcash-app/sdk` 0.1.0-alpha.12 (npm): 36/147

The ZIP 321 code a scaffolded create-zcash-app project gets (`dist/payment.js`): `parsePaymentRequest` reads
the link with `new URL()` and `URLSearchParams`, the same way as the 20-line
[`adapters/naive_adapter.mjs`](../adapters/naive_adapter.mjs), and returns one payment. It accepts 101 of the
102 invalid vectors. What that means for a payer:

- `zcash:tm…?amount=1%30` is read as **10 ZEC** (1 000 000 000 zatoshis): the same misreading as Unstoppable
  Wallet's F2 ([FINDINGS](FINDINGS.md)).
- `amount=1&amount=10` is read as 1 ZEC, silently (`zip-invalid-duplicate-amount`); `amount=50,00`, `1e3`
  and `0x10` are read through `parseFloat`.
- a memo to a transparent address and an unknown `req-` parameter are accepted (both MUST be refused).
- multi-payment links come back as one payment: the other recipients are dropped.
- `label=Coffee+shop` is read as "Coffee shop" (`label-plus-literal`); ZIP 321 has no form encoding.

Its builder, `buildPaymentRequest`, writes the same way round: `label: "Coffee shop"` becomes
`label=Coffee+shop` (a ZIP 321 wallet shows "Coffee+shop"), it builds `amount=21000000.00000001` and a memo
to a transparent address without refusing (both refused by `python -m zip321 lint`), and converts zatoshis
through a JavaScript `Number`. Found on 2026-12-20; not yet reported upstream.

### `org.zecdev:zip321` 1.0.2 (Kotlin, Zodl Android's parser): 115/147

Breaks a MUST on 11 vectors, all accepted with a value:

| vector | link (shortened) | the library read | vectors expect |
|---|---|---|---|
| `amount-invalid-1e3` | `t1…?amount=1e3` | **1000 ZEC** (`BigDecimal("1e3")`) | reject: digits and one `.` only |
| `amount-invalid-+1`, `amount-invalid-.5`, `amount-invalid-50.` | `amount=+1`, `.5`, `50.` | 1, 0.5, 50 ZEC | reject, same rule |
| `memo-padded`, `memo-padded-2`, `memo-plus` | `memo=SGk=`, `SA==`, `a+b_` | memo bytes | reject: "MUST NOT accept the characters +, /, and =" |
| `label-equals`, `label-space`, `label-slash`, `fragment` | `label=a=b`, a raw space, `/`, `#…` | accepted | reject: not `qchar` (grammar MUST NOT) |

Refuses what the ZIP allows: `memo=` (empty memo, `MemoEmpty`), `zcash:addr?` and
`?amount=1&&message=hi` (`InvalidParamName`), `ZCASH:` (case of the scheme),
an all-uppercase Sapling address (ZIP 173 allows it for QR codes), sparse
indices `address.5` + `address.9999` (`TooManyPayments`: any index from 2108 up is
refused, though the grammar allows four digits and only the number of payments is limited), and a draft ZIP 316 revision 2 `tutest` address. With two
payments it returns them in link order, not index order (`multi-order-free`).

Not counted against the app: 8 of the 12 "SHOULD" mismatches are address
checksums and Unified Address structure (`addr-*-checksum`, `addr-sapling-bech32m`,
`addr-ua-*`). The library only checks prefix and length; Zodl Android passes the
SDK's `validateAddress` as `validatingRecipients`, which this run does not
include (it needs the Android build). The amount, memo and grammar findings above
are in the library's own parsing and do not depend on that validator. The app
also refuses any request with more than one payment, so the multi-payment
results do not reach a Zodl user.

### `zip321` crate 0.9.0 and 0.9.0-rc.1 (Kotlin and Swift SDKs): 130/147 each

Both builds give the same verdict on every vector. Against 0.11.0 they
additionally accept a Sprout address (`addr-sprout`, a MUST: "Sprout addresses
MUST NOT be supported"; 0.10.0 started refusing it) and refuse a draft ZIP 316
revision 2 transparent-only `tutest` address. Every other verdict is the same as
0.11.0. Zingo (zingolib, `Cargo.lock`: `zip321` 0.11.0) parses links with the
crate through `zcash_client_backend::zip321`, so its parser is the 0.11.0 column.

## Open questions found by the run

- **Zero-valued transparent payment** (`amount-valid-0`: `zcash:t1…?amount=0`).
  The crate and `zcash-zip321` reject it (the npm package documents it as
  "which consensus rejects"); our vectors accept it because the ZIP 321 amount
  grammar allows `0`. We have not changed the vector; it is the one point where
  two independent implementations agree against it, and it should be settled
  in the ZIP text.
- **Case of names and scheme.** Only our parsers and `zcash-zip321` read
  `ZCASH:` and `AMOUNT=` case-insensitively. The tag `abnf-case` lets a wallet
  skip those vectors (`--skip-tag abnf-case`).
- **Empty requests.** The crate returns an empty `TransactionRequest` for
  `zcash:` and `zcash:?`; a wallet calling it must check for zero payments.

## An outside corpus: ZecDev zcash-zip321-test-vectors

Our 147 vectors were written by us, so our parsers pass them by construction.
[zecdev/zcash-zip321-test-vectors](https://github.com/zecdev/zcash-zip321-test-vectors)
(MIT, commit `f76de74`) is a corpus of 51 vectors written by other people for the
Swift and Kotlin ZIP 321 libraries and checked against the librustzcash `zip321`
crate. `tools/zecdev_corpus.py` converts it to our vector format without
touching a URI (memo base64 to hex, `amountZat` to a string; `--check` re-converts
and compares), so every adapter above runs it unchanged:

```sh
python -m zip321 conformance --vectors tools/conformance/zecdev/zecdev-vectors.json -- <adapter>
```

| parser | agrees with the corpus | raw outcomes |
|---|---:|---|
| zcash-devtool `inspect` at `8bb1378` (librustzcash, the corpus's own reference) | 50/51 | [`zcash-devtool-inspect.json`](../tools/conformance/zecdev/results/zcash-devtool-inspect.json) |
| zcash-zip321 0.1.1 (npm) | 49/51 | [`zcash-zip321-0-1-1-npm.json`](../tools/conformance/zecdev/results/zcash-zip321-0-1-1-npm.json) |
| zip321-kit (Python) | 48/51 | [`zip321-kit-python.json`](../tools/conformance/zecdev/results/zip321-kit-python.json) |
| zip321-kit `web/zip321.js` | 48/51 | [`zip321-kit-web-zip321-js.json`](../tools/conformance/zecdev/results/zip321-kit-web-zip321-js.json) |
| @z-labs/zip321 0.1.1 (npm) | 29/51 | [`z-labs-zip321-0-1-1-npm.json`](../tools/conformance/zecdev/results/z-labs-zip321-0-1-1-npm.json) |

devtool, which uses the corpus's reference crate, disagrees only on the one
vector the corpus itself marks as beyond that crate (`oracleSkip`: a testnet
address under a mainnet context). That is also a check that the conversion kept
every vector's meaning.

Our parsers disagree with the corpus on three vectors, and each is a point
already listed above (in "Open questions" and the "stricter reading" table);
the corpus found nothing new in our code:

| vector | corpus | zip321-kit | why we keep ours |
|---|---|---|---|
| `structure_empty_request` (`zcash:`) | valid, 0 payments | `EMPTY_REQUEST` | the ZIP 321 ABNF needs an address or `?` after `zcash:` (`zcashurn = "zcash:" ( zcashaddress [ "?" zcashparams ] / "?" zcashparams )`), and URIs that do not match the grammar MUST NOT be accepted |
| `structure_empty_request_query_marker` (`zcash:?`) | valid, 0 payments | `NO_PAYMENTS` | our stricter reading, not a MUST: the grammar admits it, but the ZIP describes a request as "having one or more payments", and a request with no payment cannot be paid |
| `spec_invalid_zero_valued_transparent_output` (`tm…?amount=0`) | invalid | accepted | the amount grammar allows `0`; the crate, `zcash-zip321` and now this corpus reject it as a consensus matter. Three sources against one: this is the strongest open question, and it belongs in the ZIP text |

@z-labs/zip321 fails the same way as on our vectors: it checks no addresses and
accepts `amount=1%30`-style percent-encoding (`invalid_percent_encoded_amount`).

## TEX addresses: cryppit zcash-tex-vectors (ZIP 320)

[cryppit/zcash-tex-vectors](https://github.com/cryppit/zcash-tex-vectors) (MIT,
version 3, commit `5fc7244`, copied unmodified to `tools/conformance/tex/`) has
35 cases written by someone else: TEX addresses to decode, transparent
addresses to turn into their TEX form, and four ZIP 321 payment requests that
pay a TEX address. Each case is read on its own consumer network.
`tools/conformance/tex/run_tex.py` compares valid or rejected and, for valid
cases, every field the vector gives (network, key hash, P2PKH form,
scriptPubKey, TEX form, recipients):

```sh
python tools/conformance/tex/run_tex.py          # Python parser
python tools/conformance/tex/run_tex.py --js     # web/zip321.js, the page's parser (Node)
```

| parser | result | raw outcomes |
|---|---|---|
| zip321-kit (Python) | agree 33/33, 2 optional not counted | [`zip321-kit-python.json`](../tools/conformance/tex/results/zip321-kit-python.json) |
| zip321-kit `web/zip321.js` | agree 33/33, 2 optional not counted | [`zip321-kit-web-zip321-js.json`](../tools/conformance/tex/results/zip321-kit-web-zip321-js.json) |

The two optional cases use `texregtest`, a librustzcash/Zebra convention that
ZIP 320 does not specify; both parsers reject it, which the vectors allow. A
TEX recipient with a memo is refused with `MEMO_ON_TRANSPARENT`, also at index 1
of a multi-payment request. `tests/test_tex_vectors.py` runs both parsers and
checks these numbers. The run found nothing to fix in our code. Not run on these
vectors: the `zip321` crate and the npm packages (no address-decoding adapter
was written for them; their TEX handling inside links shows in the 147-vector table).

## Reproduce

```sh
# Rust crate (needs cargo; downloads crates once)
cargo build --release --manifest-path tools/conformance/rust/Cargo.toml
python -m zip321 conformance --include-placeholders -- tools/conformance/rust/target/release/zip321-conformance-adapter

# npm packages (installs exactly the two pinned versions)
(cd tools/conformance/js && npm install --ignore-scripts)
python -m zip321 conformance --include-placeholders -- node tools/conformance/js/zcash_zip321_adapter.mjs
python -m zip321 conformance --include-placeholders -- node tools/conformance/js/zlabs_zip321_adapter.mjs

# Kotlin and Swift SDK backends: the crate versions their Cargo.lock files pin
cargo build --release --manifest-path tools/conformance/rust-0.9/Cargo.toml
cargo build --release --manifest-path tools/conformance/rust-swift-sdk/Cargo.toml
python -m zip321 conformance --include-placeholders -- tools/conformance/rust-0.9/target/release/zip321-conformance-adapter-09

# org.zecdev:zip321 (Zodl Android's parser; downloads it from Maven Central, needs JDK 21+
# and kotlin-compiler-embeddable in ~/.gradle as below)
python tools/conformance/kotlin-zecdev/build.py --out build/zecdev
python -m zip321 conformance --include-placeholders -- java -cp "build/zecdev/zecdev-adapter.jar;build/zecdev/libs/*" zip321kit.zecdevadapter.AdapterKt

# Unstoppable Wallet (needs a JDK, a wallet checkout that was built once with
# Gradle - for kotlin-compiler-embeddable in ~/.gradle - and the Android SDK)
python tools/conformance/kotlin-uw/build.py --wallet path/to/unstoppable-wallet-android --out build/uw
#   prints the adapter command, e.g. java -cp "build/uw/uw-adapter.jar;build/uw/libs/*" zip321kit.uwadapter.AdapterKt
python -m zip321 conformance --include-placeholders -- java -cp "build/uw/uw-adapter.jar;build/uw/libs/*" zip321kit.uwadapter.AdapterKt
#   (use ':' instead of ';' in the class path on Linux and macOS)

# all at once: this table and tools/conformance/results/*.json
python tools/conformance/report.py --out tools/conformance/results \
  --parser "zip321-kit (Python)=" \
  --parser "zip321 crate 0.11.0 (Rust)=tools/conformance/rust/target/release/zip321-conformance-adapter" \
  --parser "zcash-zip321 0.1.1 (npm)=node tools/conformance/js/zcash_zip321_adapter.mjs"
```

None of this runs in CI: it needs a Rust toolchain, network access for crates
and npm, and a local wallet build. The adapters are small and kept in the repo
so the run can be repeated.

### Not done

- The Unstoppable Wallet run uses the wallet's parser files with stubs for
  `BlockchainType`, `TokenType`, the scheme helpers and the `AddressUri` entity,
  not the wallet's own Gradle test task (that needs the whole Android app
  build). The stubs only decide the scheme prefix and the EVM branch; the
  `zcash:` logic is the wallet's own code.
- The Kotlin and Swift SDKs were run as the `zip321` crate builds their `Cargo.lock` files pin, not through the
  SDKs' own JNI / C entry points (those need the Android and Apple toolchains).
- Zodl Android was run as the library it calls, without the SDK's address validator it passes in.
- Zodl iOS (its Swift ZIP 321 library, `swift-zcash-payment-uri`) and YWallet were not run: no Swift toolchain
  here, and YWallet's parser was not isolated.

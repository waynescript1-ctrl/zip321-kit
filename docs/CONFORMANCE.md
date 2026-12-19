# Conformance against real parsers

The 147 vectors in `zip321/vectors/zip321-vectors.json` were run against four
ZIP 321 parsers that this project did not write, plus our own two. Every number
below comes from an actual run on 2026-12-19 (Windows 11, Python 3.13.5,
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

npm was searched for `zip321`, `zip-321`, `zcash uri`, `zcash payment`. Two
packages parse `zcash:` URIs and were run. `zcash-zip321-alpha` (Rust bindings,
alpha) and `zip321-uri` (empty placeholder) were not.

## Results

Pass = valid vector accepted with the expected payment fields, or invalid vector
rejected. Error codes are not compared (each parser names errors differently).
A vector can have several tags, so the group rows overlap.

| vector group | n | zip321-kit (Python) | zip321-kit web/zip321.js | zip321 crate 0.11.0 (Rust) | Unstoppable Wallet AddressUriParser | zcash-zip321 0.1.1 (npm) | @z-labs/zip321 0.1.1 (npm) |
|---|---:|---:|---:|---:|---:|---:|---:|
| all | 147 | **147/147** | **147/147** | 132/147 | 100/147 | 145/147 | 83/147 |
| zip-321-example | 14 | **14/14** | **14/14** | 13/14 | 8/14 | **14/14** | 5/14 |
| unstoppable-pr | 56 | **56/56** | **56/56** | 53/56 | 48/56 | **56/56** | 35/56 |
| syntax | 11 | **11/11** | **11/11** | 7/11 | 3/11 | **11/11** | 5/11 |
| text | 11 | **11/11** | **11/11** | 9/11 | 9/11 | **11/11** | 8/11 |
| amount | 24 | **24/24** | **24/24** | 23/24 | **24/24** | 23/24 | 22/24 |
| memo | 22 | **22/22** | **22/22** | **22/22** | 17/22 | **22/22** | 10/22 |
| multi | 10 | **10/10** | **10/10** | 9/10 | 4/10 | **10/10** | 7/10 |
| address | 27 | **27/27** | **27/27** | 24/27 | 12/27 | 26/27 | 11/27 |
| unified | 11 | **11/11** | **11/11** | **11/11** | 4/11 | 10/11 | 4/11 |
| asset | 7 | **7/7** | **7/7** | 6/7 | 6/7 | **7/7** | 2/7 |
| abnf-case | 2 | **2/2** | **2/2** | 0/2 | 0/2 | **2/2** | 0/2 |
| network-context | 2 | **2/2** | **2/2** | 1/2 | 1/2 | **2/2** | 1/2 |
| zip316-rev2 | 3 | **3/3** | **3/3** | **3/3** | 1/3 | 2/3 | 1/3 |
| *valid vectors accepted* | 45 | 45/45 | 45/45 | 37/45 | 34/45 | 43/45 | 42/45 |
| *invalid vectors rejected* | 102 | 102/102 | 102/102 | 95/102 | 66/102 | 102/102 | 41/102 |

Our own two parsers pass by construction (the vectors were written with them);
they are in the table as the reference column, not as a result.

## Mismatches, parser by parser

### `zip321` crate 0.11.0 (Rust): 132/147

Differences that are real disagreements with ZIP 321 as the vectors read it:

| vector | URI (shortened) | crate did | vectors expect |
|---|---|---|---|
| `label-bad-escape` | `?label=%ZZ` | accepted, label = `%ZZ` | reject: `%` must be followed by two hex digits (RFC 3986 `pct-encoded`) |
| `label-truncated-escape` | `?label=ab%4` | accepted, label = `ab%4` | reject, same reason |
| `empty-request` | `zcash:` | accepted, 0 payments | reject: no payment |
| `no-payments` | `zcash:?` | accepted, 0 payments | reject: no payment |
| `addr-mixed-networks` | `t1…` and `tm…` in one request | accepted | reject (our interpretation: one transaction cannot pay both networks) |
| `network-context-mismatch` | mainnet address, wallet on testnet | accepted | reject; the crate's `from_uri` has no network argument, the caller must compare |
| `unknown-optional-valueless` | `?amount=1&flag` | `ParseError` | accept: ZIP 321 `otherparam` allows a name without `=value` |
| `empty-params-between` | `?amount=1&&message=hi` | `ParseError` | accept: the grammar allows an empty `zcashparam` between `&` |
| `amount-valid-0` | `t1…?amount=0` | `ZeroValuedTransparentOutput` | accept (see "Open questions") |

Differences of interpretation or scope, not bugs:

| vector | crate did | why |
|---|---|---|
| `scheme-uppercase` (`ZCASH:…`) | `ParseError` | the crate matches `zcash:` case-sensitively; RFC 3986 says schemes are case-insensitive |
| `key-uppercase` (`AMOUNT=1`) | accepted, amount ignored | names are case-sensitive in the crate; the vectors read ABNF literals as case-insensitive (tag `abnf-case`) |
| `key-case-duplicate` (`amount=1&Amount=2`) | accepted | same as above |
| `addr-sapling-uppercase` | accepted, address returned lowercase | the crate re-encodes the address; only the output form differs |
| `zip-valid-assets-fixed`, `asset-ua-orchard` | `ParseError` on `req-asset` | the crate does not implement `req-asset`, so rejecting the `req-` parameter is the correct ZIP 321 behaviour for it |

### Unstoppable Wallet `AddressUriParser`: 100/147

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

## Reproduce

```sh
# Rust crate (needs cargo; downloads crates once)
cargo build --release --manifest-path tools/conformance/rust/Cargo.toml
python -m zip321 conformance --include-placeholders -- tools/conformance/rust/target/release/zip321-conformance-adapter

# npm packages (installs exactly the two pinned versions)
(cd tools/conformance/js && npm install --ignore-scripts)
python -m zip321 conformance --include-placeholders -- node tools/conformance/js/zcash_zip321_adapter.mjs
python -m zip321 conformance --include-placeholders -- node tools/conformance/js/zlabs_zip321_adapter.mjs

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
- Older versions of the `zip321` crate were not run.
- Zashi, YWallet, Zingo and other wallets with their own parsers were not run.

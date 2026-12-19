# Reference run: zcash-devtool

[zcash-devtool](https://github.com/zcash/zcash-devtool) is the developer CLI of
the Zcash core team, built on librustzcash. Its `inspect` command recognises a
ZIP 321 URI (it calls `zip321::TransactionRequest::from_uri`) and prints the
parsed request. All 147 vectors were run through it on 2026-12-19.

| | |
|---|---|
| devtool commit | `8bb1378341765f2f0c88499a0b35581f24c905c1` |
| build | `cargo build --release --locked` (Rust 1.100.1, WSL Ubuntu) |
| crates it uses | `zip321` 0.11.0, `zcash_address` 0.15.1, `zcash_protocol` 0.12.1 (from its `Cargo.lock`) |
| command per vector | `zcash-devtool inspect "<uri>"` (output on stderr, exit 2 when nothing matches) |
| re-run | `python tools/devtool_compare.py --json tools/conformance/results/zcash-devtool-inspect.json` |
| raw outcomes | [`tools/conformance/results/zcash-devtool-inspect.json`](../tools/conformance/results/zcash-devtool-inspect.json) |

`tools/devtool_compare.py` finds the binary (`--devtool`, `$ZCASH_DEVTOOL`,
`PATH`, or `~/zcash-devtool/target/release/zcash-devtool` in WSL on Windows),
passes each URI byte for byte, turns the printed text into the adapter protocol
of `zip321/conformance.py` and compares. Without the binary it prints build
hints and exits 0. `tests/test_devtool_compare.py` covers the text parsing.

## Result

**132/147**, the same 15 vectors as the `zip321` crate 0.11.0 adapter in
[CONFORMANCE.md](CONFORMANCE.md). That is expected (devtool uses the same crate
version) and it is an independent check of our Rust adapter: a second program,
written by the Zcash developers, gives the same verdict on every vector.

| vector | devtool did | kind (see CONFORMANCE.md) |
|---|---|---|
| `empty-request` (`zcash:`) | accepted, 0 payments | breaks the spec (MUST) |
| `label-bad-escape`, `label-truncated-escape` | accepted, label kept with the raw `%` | breaks the spec (MUST) |
| `network-context-mismatch` | accepted (no network argument) | misses a SHOULD |
| `unknown-optional-valueless`, `empty-params-between` | not recognised | refuses an allowed URI |
| `scheme-uppercase`, `key-uppercase`, `key-case-duplicate` | case-sensitive | our stricter reading |
| `addr-mixed-networks` | accepted | our stricter reading |
| `amount-valid-0` | not recognised (zero transparent output) | our stricter reading |
| `no-payments` | accepted, 0 payments | our stricter reading |
| `addr-sapling-uppercase` | accepted, address printed lowercase | our stricter reading |
| `zip-valid-assets-fixed`, `asset-ua-orchard` | not recognised (`req-asset` not implemented) | our stricter reading |

When devtool rejects a URI it does not say why: every other parser is tried
after ZIP 321 and the final message is "String does not match known Zcash data
formats." The script records that as `NOT_ZIP321`.

Two memos cannot be compared byte for byte: devtool prints a ZIP 302 "future"
memo (first byte 0xF5, 0xF6 with data, 0xF7 to 0xFE) only as its first byte,
`Memo::Future(fb)`. For `memo-512` and `memo-dash-underscore` the script checks
that first byte (both match) and leaves the rest out of the comparison. Every
other memo, address, amount, label and message that devtool printed matched
the vectors.

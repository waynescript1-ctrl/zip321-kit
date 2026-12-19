# Feature comparison: zip321-kit and ZecLink Studio

[ZecLink Studio](https://github.com/zakidev-369/ZCashkz_Project) is another Zcash
payment-request tool (ZIP 321). The middle column copies the feature list from its
README as written on 2026-12-19; we did not run or test it. The right column says
where each feature lives in this repository and which test covers it.

| Feature | ZecLink Studio (README claim) | zip321-kit (file, test) |
|---|---|---|
| ZIP 321 generate and inspect | "ZIP 321 payment request generation and inspection" | `zip321/uri.py` (`build`, `parse`), CLI `make` / `parse` / `lint`, page tabs Create and Check; [tests/test_uri.py](../tests/test_uri.py), [tests/test_vectors.py](../tests/test_vectors.py) (147 conformance vectors with exact error codes) |
| Mainnet and testnet address validation | "Mainnet and testnet address validation" | `zip321/address.py`: P2PKH, P2SH, Sapling, Unified (F4Jumble, ZIP 316 rules), TEX (ZIP 320); main, test, regtest; `--network` rejects the other network; [tests/test_address.py](../tests/test_address.py) against the official zcash-test-vectors |
| Shielded-only guard | "Shielded-only privacy guard" | `zip321/shielded.py`, `--shielded-only` for `make`, `qr`, `parse`; "Shielded only" switch on the page. Flags t-addresses, TEX and Unified Addresses that carry a P2PKH/P2SH receiver; [tests/test_shielded.py](../tests/test_shielded.py) (every official UA vector), `test_js_shielded_only_equals_python` in [tests/test_web_js.py](../tests/test_web_js.py) |
| Multi-recipient payments | "Multi-recipient payments" | `paramindex` in `build` / `parse`, "Add recipient" on the page, per-recipient memos; [tests/test_uri.py](../tests/test_uri.py); link-vs-invoice check catches an added or swapped recipient: [tests/test_invoice.py](../tests/test_invoice.py) |
| QR code and PNG export | "QR code generation and PNG export" | `zip321/qr.py`: SVG, PNG (standard library only), terminal; CLI `qr --png`, `make --png`; page buttons Download PNG / SVG, files named `zcash-payment-<hash>`; [tests/test_qr.py](../tests/test_qr.py), [tests/test_qr_png.py](../tests/test_qr_png.py) (pixels read back against the matrix, OpenCV decode), headless page check in [tools/browser_check.js](../tools/browser_check.js) |
| Python API and CLI | "Python API and CLI" | `zip321/__init__.py`; CLI `make`, `qr`, `parse`, `lint`, `check-invoice`, `guard`, `mcp`, `scan`, `privacy`, `walletconnect`, `address`, `conformance`, `adapter`; [tests/test_cli.py](../tests/test_cli.py) |
| Automated tests | "25/25 automated tests passed" | `python -m pytest -q`: 830 tests, all passed with every optional part present; the exact counts per system are in [README §6](../README.md#6-testing); CI on Python 3.11 to 3.13 ([.github/workflows/tests.yml](../.github/workflows/tests.yml)) |
| Other parsers checked | not listed | the same vectors run against the `zip321` Rust crate, Unstoppable Wallet's parser, two npm packages and `zcash-devtool`; our parser run against ZecDev's 51-vector corpus written by others (48/51, the 3 differences explained): [CONFORMANCE.md](CONFORMANCE.md) |
| Link compared with an invoice | not listed | `check-invoice`, third tab of the page: [tests/test_invoice.py](../tests/test_invoice.py) |
| Languages | not listed | kk / ru / en for the page, error codes and `lint`: `test_translations_complete` in [tests/test_web_js.py](../tests/test_web_js.py) |
| Runs offline as one file | not listed | `dist/zip321-kit.html`, `connect-src 'none'`, hashed inline scripts: [tests/test_single_file.py](../tests/test_single_file.py) |

## Next to the Zcash Wallet Devtools proposal

[Zcash Wallet Devtools](https://forum.zcashcommunity.com/t/zcash-wallet-devtools-privacy-aware-debugging-toolkit-for-web-developers/59218)
is a grant proposal (posted 11 November 2026) for a privacy-aware
debugging toolkit for web developers. The middle column quotes its plan; the right column says what of
the same ground already runs here, and what does not.

| Planned item | Proposal (forum post) | zip321-kit today |
|---|---|---|
| ZIP 321 diagnostics | "Inspect payment request lifecycle events and troubleshoot integration issues" | the request itself, not its lifecycle: `lint` (every problem with its ZIP 321 section, kk/ru/en), `check-invoice`, `privacy`, and the conformance suite for the parser a web app uses ([CONFORMANCE.md](CONFORMANCE.md)); no event timeline |
| Privacy-aware logging | "Protect sensitive wallet information by default" | after the fact, not at write time: `scan PATH` finds seed phrases, spending, WIF and viewing keys in logs and fails (exit 1) without printing them; links and addresses are listed as exposures ([tests/test_scan.py](../tests/test_scan.py)). No logger wrapper that redacts as it writes |
| Wallet integration | "Initial support for one compatible Zcash wallet SDK" | `walletconnect`: a link as the Zcash Wallet Adapter's `zcash_transfer` request, strictly checked first ([tests/test_walletconnect.py](../tests/test_walletconnect.py)); a QR built here was scanned and paid in Unstoppable KZ ([LIVE_PAYMENT.md](LIVE_PAYMENT.md)) |
| TypeScript SDK, dashboard inside the app | instrumentation and a visual panel | not here: `web/zip321.js` is a browser parser with the Python one's error codes, and the page is a standalone checker, not a panel inside someone's app |
| Bilingual documentation | English and Spanish | English, Kazakh and Russian: page, CLI messages, [SDK_EXAMPLES.kk.md](SDK_EXAMPLES.kk.md), [SDK_EXAMPLES.ru.md](SDK_EXAMPLES.ru.md) |
| Open source, tests | MIT, automated tests, npm | MIT, the test count above, not on npm or PyPI (install from GitHub) |

The two fit together: a devtools panel could call the same vectors and the same `lint` codes, so a web
developer sees why a link fails in the words the ZIP uses.

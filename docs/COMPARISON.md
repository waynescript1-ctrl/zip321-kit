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
| Python API and CLI | "Python API and CLI" | `zip321/__init__.py`; CLI `make`, `qr`, `parse`, `lint`, `check-invoice`, `attacks`, `guard`, `mcp`, `scan`, `privacy`, `walletconnect`, `monitor`, `txcheck`, `frost-check`, `recovery-check`, `address`, `memo`, `conformance`, `adapter`; [tests/test_cli.py](../tests/test_cli.py) |
| Automated tests | "25/25 automated tests passed" | `python -m pytest -q`: 1210 tests, all passed with every optional part present; the exact counts per system are in [README §6](../README.md#6-testing); CI on Python 3.11 to 3.13 ([.github/workflows/tests.yml](../.github/workflows/tests.yml)) |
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

## Next to Z-Lens

[Z-Lens](https://github.com/peri-ml/z-lens) (MIT, Python) is an offline ZIP 321 inspector and
builder with a Streamlit workbench. It was cloned at commit `d72dd7a` (2026-12-20), installed in its
own virtual environment, and its parser `zlens.zip321.parse_zip321_uri` was run against the same 147
vectors as every other parser in [CONFORMANCE.md](CONFORMANCE.md), through
[`tools/conformance/zlens/zlens_adapter.py`](../tools/conformance/zlens/zlens_adapter.py). Its own test
suite in that environment: 258 passed, 2 skipped, 1 failed (a check of its README text). The raw run, with
Z-Lens's message for every vector that did not pass, is in [runs/zlens-2026-12-20.txt](runs/zlens-2026-12-20.txt);
every outcome in [`tools/conformance/results/z-lens-d72dd7a-python.json`](../tools/conformance/results/z-lens-d72dd7a-python.json).

### What each does

| | Z-Lens `d72dd7a` | zip321-kit |
|---|---|---|
| ZIP 321 parse and build, multi-recipient | yes (CLI `inspect`, `build`; Streamlit) | yes (CLI `parse`, `lint`, `make`; page) |
| `req-asset` payments | rejected as unsupported (stated in its README) | parsed and built |
| Addresses | transparent, Sapling, TEX, Unified rev0 with F4Jumble and receiver layout; rev2 (`zu`/`tu`) refused as draft | the same, plus ZIP 316 rev2 draft prefixes; main, test, regtest |
| Network argument (refuse the other network) | none | `--network` |
| Memo tools | `memo encode/decode` with UTF-8 byte budget | `memo encode/decode` (added after this comparison), bytes left, hex, ZIP 302 kind |
| Link compared with a trusted invoice | `diff` (exit 0 / 1 / 2) | `check-invoice` (exit 0 / 1 / 2) |
| Privacy notes | privacy classification of a request | `privacy`, shielded-only and Orchard-only switches |
| Secrets in input | heuristic seed/key detection on inputs | `scan PATH` over files and logs |
| Wallet behaviour | heuristic wallet-compatibility notes (stated as advisory) | none as notes; instead the vectors run against 9 other parsers, including the ones wallet SDKs link, and `python -m zip321 fuzz` runs 10 000 generated links through 8 parsers, Zingo Mobile's own `parseZcashURI` among them |
| Guard / allowlist for AI agents | no | `guard` (ALLOW/DENY under a payee policy) |
| MCP server | no | `mcp` |
| Browser extension | no | Chrome extension (`extension/`) |
| Network use | none: no lookups; Streamlit serves the UI on localhost, usage stats off in its config | none: one offline HTML file, `connect-src 'none'` |
| QR | `qrcode[pil]` in the Streamlit UI | standard-library SVG, PNG and terminal QR, CLI and page |
| UI | Streamlit workbench (needs a Python server), English | single HTML file, kk / ru / en |
| KZT | ZEC / USD / KZT conversion from static, labeled demo rates (no live rate) | none |
| Paid on testnet | Zingo PC, 0.1 TAZ with memo (its `docs/wallet-observations.md`) | Unstoppable KZ on an Android emulator and a desktop wallet ([LIVE_PAYMENT.md](LIVE_PAYMENT.md)) |
| Tests | 261 collected | the count in [README §6](../README.md#6-testing) |

### Measured: the 147 vectors

**137/147** (valid accepted 38/45, invalid rejected 99/102). Error codes are not compared: Z-Lens
returns messages, not codes. By group: memo 22/22, multi 10/10, text 11/11, the `unstoppable-pr` set
56/56, ZIP 321 examples 13/14, amount 23/24, address 25/27, syntax 7/11, abnf-case 0/2.

The ten vectors where it differs from the expected result:

| vector | input | expected per ZIP 321 | Z-Lens |
|---|---|---|---|
| `key-uppercase` | `?AMOUNT=1` | accept, amount 1 ZEC (ABNF literals are case-insensitive, RFC 5234 §2.3) | accepts, ignores `AMOUNT` as an unknown optional parameter: the request has no amount |
| `key-case-duplicate` | `?amount=1&Amount=2` | reject: the same key twice | accepts with amount 1, `Amount` ignored |
| `unknown-optional-needs-address` | `zcash:<zs1…>?foo.3=x` | reject: any parameter with index 3 needs `address.3` | accepts, `foo.3` ignored with a warning |
| `empty-params-between` | `?amount=1&&message=hi` | accept: `zcashparam` is optional in the grammar | rejects ("Empty query parameter segment") |
| `empty-query` | `zcash:<zs1…>?` | accept, same grammar rule | rejects ("Empty query string after '?'") |
| `amount-valid-0` | `?amount=0` | accept, 0 zatoshi | rejects; its README states this as its own policy, not a ZIP 321 rule |
| `zip-valid-assets-fixed`, `asset-ua-orchard` | `req-asset=…` | accept | rejects: `req-asset` unsupported, as its README states |
| `addr-ua-rev2-tu-transparent` | `zcash:tutest1…` | accept (ZIP 316 rev2 draft) | rejects: rev2 prefixes not validated, as its message states |
| `network-context-mismatch` | mainnet `t1…` in a testnet context | reject | accepts: its parser takes no network argument, so this vector cannot be expressed |

Five of the ten are choices Z-Lens documents (zero amount, `req-asset`, rev2, no network argument).
The first five are grammar readings. Of those, `key-uppercase`, `key-case-duplicate` and
`empty-params-between` are also not passed by the `zip321` crate 0.11.0 and zcash-devtool;
`unknown-optional-needs-address` and `empty-query` are passed by both ([CONFORMANCE.md](CONFORMANCE.md)). Z-Lens accepts
none of the invalid vectors about memos, amounts, percent-encoding or `req-` parameters.

### What Z-Lens has that this kit does not

- A Streamlit builder with forms for several recipients, a fiat (USD/KZT) input with labeled static rates,
  privacy classification and wallet notes on one screen.
- Fiat conversion at all: this kit has no KZT or USD amounts.
- Wallet-compatibility notes per address kind (advisory, as it says).
- A memo encode/decode command with a byte budget: the kit had the functions but no command; `memo`
  was added after this comparison ([tests/test_cli.py](../tests/test_cli.py)).


## Next to zip321-gen (same week, read 20 Dec 2026)

[zip321-gen](https://github.com/vladi288777-blip/zip321-gen) is a browser generator for ZIP 321 links and QR codes. Facts from its README as posted; nothing of it was run here.

| | zip321-gen (README claim) | zip321-kit |
|---|---|---|
| Build a link and QR in the browser, nothing leaves the device | yes | yes: page tab Create, one offline file `dist/zip321-kit.html` with `connect-src 'none'` |
| Tests | 26 unit tests, 2112 JS/Python parity cases | 1210 pytest tests; 147 conformance vectors, `passed 145/145` |
| Checked in a wallet | one mainnet Unified link pasted into Zkool | links paid on testnet from a wallet app, refunds read from the chain ([README](../README.md), first screen) |
| QR scanned by a phone | "not checked yet" | scanned by Unstoppable KZ on an Android emulator and paid, tx `37dad241…0019` |
| Other wallets' parsers | not listed | the same vectors run against seven outside parsers; 17 MUST violations found in Unstoppable Wallet, fix proposed upstream; a 10 000-link differential fuzz through 8 parsers, Zingo Mobile's own `parseZcashURI` among them (103 findings, none against the kit; [README](../README.md#differential-fuzz-one-generated-corpus-through-every-local-parser)) |
| Sees the chain | "can't confirm that a payment arrived" | `txcheck`, `refund-check`, `monitor --consensus` |

Where zip321-gen is simpler: one small page and no install, which is easier to embed in a shop with a few lines of JS.

# zip321-kit

A strict ZIP 321 payment-link toolkit for Zcash: a Python library and CLI that
build and validate `zcash:` payment URIs and QR codes, a conformance test suite
that any wallet's parser can be run against, and an offline web page (kk / ru / en)
that creates and checks payment links and explains every error in plain words.

> **Found in Zcash.** This kit's vectors and fuzzing found that Unstoppable Wallet reads `amount=1%30` as **10 ZEC** (fix in [PR #10080](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10080), open), a malformed value in the ZIP 321 text itself ([zcash/zips#1604](https://github.com/zcash/zips/pull/1604), open), and ZIP 321 MUST violations in other parsers: Unstoppable 17 (0 in our fork, which now agrees on 127 of the 147 vectors), `@z-labs/zip321` 39, the `zip321` crate and zcash-devtool 3.
> Evidence here: [docs/FINDINGS.md](docs/FINDINGS.md), [docs/CONFORMANCE.md](docs/CONFORMANCE.md). Every finding of the five tools, with before and after: [ashyq-qor.pages.dev/#/findings](https://ashyq-qor.pages.dev/#/findings).

> **Accountable privacy.** Zcash lets people stay private while what must be accountable can be proven.
> zip321-kit is the first step of that path: a payment link that means exactly what it says, checked before
> anyone pays. It is one of five tools on one path (zip321-kit, Unstoppable KZ, Zingo × ZNS, Ashyq Qor, Mör):
> [docs/ACCOUNTABLE_PRIVACY.md](docs/ACCOUNTABLE_PRIVACY.md).

## Quickstart (under a minute)

1. **Open `web/index.html`** in a browser (double-click; works offline), or the hosted copy at [zip321-kit.pages.dev](https://zip321-kit.pages.dev/). Go to "Check a link" and press **Try a dangerous link**. It pastes
   `zcash:tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU?amount=1%30` and refuses it with the reason: `%30` is a percent-encoded `0`, so a person reads
   1 ZEC, while a parser that decodes `%` before parsing reads **10 ZEC**. Unstoppable Wallet's parser did exactly that
   ([FINDINGS F2](docs/FINDINGS.md), fix in [PR #10080](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10080), open).
2. **Same check in the terminal** (Python 3.11+, no install):
   ```sh
   python -m zip321 lint "zcash:tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU?amount=1%30" --lang en
   ```
3. **Compare a link with the invoice** (a swapped QR that keeps the 1 ZEC total but adds a recipient):
   ```sh
   python -m zip321 check-invoice "zcash:?address=tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU&amount=0.9&label=Coffee%20shop&address.1=tmH13Jfv1yrb7GzevhvMaYS61VPLxw8e8Yk&amount.1=0.1" --invoice docs/invoice-example.json
   ```
   Exit code 1 and three lines: the amount differs, an extra recipient, same total with a different split. The page has the
   same check in its third tab, with one-click examples.
4. **Run the conformance table** (147 vectors against the built-in parser, 2 of them with the ZIP's placeholder addresses skipped unless `--include-placeholders`; point it at your own wallet's parser with an adapter, see section 5):
   ```sh
   python -m zip321 conformance
   ```

| What is proven | What is not |
|---|---|
| These links mean exactly the amounts, memos and recipients shown, per ZIP 321: checked by 147 vectors and the official zcash-test-vectors (F4Jumble, Unified Addresses). | That the wallet **you** use parses a link the same way. Run the conformance against it. |
| A link built by this kit was scanned as a QR code by a mobile wallet, Unstoppable KZ on an Android emulator, and paid on testnet: tx `37dad241…0019`, block 4763020, memo `AQ1\|auyl-mektep\|115X5DVS\|path live: one donation` ([docs/LIVE_PAYMENT.md](docs/LIVE_PAYMENT.md) §2; the whole path in [ashyq-qor PATH_LIVE.md](https://github.com/waynescript1-ctrl/ashyq-qor/blob/main/docs/PATH_LIVE.md)). An earlier link was paid from a desktop wallet with the memo arriving byte for byte: tx `9f76e7ed…3817`, block 4762687. | A physical phone: the mobile payment ran on an emulator. Zashi and YWallet were not run. Two payments, testnet only. |
| Addresses are checked for encoding, length, checksum and network. | Who owns an address, or that it is a valid curve point: no network checks are made. |

Pitfalls we ran into, each with a vector: [docs/GOTCHAS.md](docs/GOTCHAS.md).

Feature by feature next to another ZIP 321 tool, with the test for each row: [docs/COMPARISON.md](docs/COMPARISON.md).

Where this kit sits on the path of one donation:

![Path of one donation: payment link checked (zip321-kit), paid from a wallet in tenge terms (Unstoppable KZ), recipient name verified (Zingo × ZNS), fund books, votes, audit and paid AI report (Ashyq Qor), documents sealed with a proof (Mör)](docs/path-of-money.svg)

## One file, offline

Download **`dist/zip321-kit.html`** (one file, about 160 KiB; also at [zip321-kit.pages.dev/zip321-kit](https://zip321-kit.pages.dev/zip321-kit)) and open it in any browser. All scripts and styles are
inside it, it makes no network requests (`connect-src 'none'`), and its Content-Security-Policy lists the SHA-256 hash
of every inlined script, so no other code can run in it. It has the same three tabs as `web/index.html`: create a link,
check a link, compare a link with an invoice. To rebuild it from `web/`: `python tools/build_single.py`
(`--check` tells whether the committed copy is current; the tests run that check and the headless page test on both pages).

## Demo

- **Link to your video presentation:** will be added with the submission.
- **Link to your application:** the offline page `web/index.html`, or the same page as one file, `dist/zip321-kit.html`; hosted at [zip321-kit.pages.dev](https://zip321-kit.pages.dev/), the single file at [zip321-kit.pages.dev/zip321-kit](https://zip321-kit.pages.dev/zip321-kit) (download it to use offline). To open it, double-click the file (or open it in any browser): links, QR codes and error explanations (kk / ru / en) work without a network connection.

**Try it in 60 seconds** (Python 3, no dependencies):

```sh
python -m zip321 parse "zcash:t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC?amount=1&memo=SGk"
python -m zip321 lint --lang en "zcash:t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC?amount=1,5&memo=SGk&req-x=1"
python -m zip321 conformance
```

The first command reports `MEMO_ON_TRANSPARENT`, the second lists every problem in the link with its ZIP 321 section, the third runs the conformance vectors on the built-in parser.


## Category VI: what is asked and where it is

Category VI is Developer Tools & Infrastructure; its suggested starter project is
a payment link generator.

| asked | where it is |
|---|---|
| A payment link generator | `web/index.html` (offline page, kk/ru/en: links, QR, SVG) and `python -m zip321 make` |
| It works | `python -m pytest -q` (see §6), 147 conformance vectors, CI on every push (`.github/workflows/tests.yml`) |
| Real use of Zcash | ZIP 321, 316, 320, 173, 227 implemented from the specs and checked against the official zcash-test-vectors; an error in ZIP 321's own example, fix proposed upstream (open): [zcash/zips#1604](https://github.com/zcash/zips/pull/1604); links built by `python -m zip321 make` paid on testnet: one scanned and paid in Unstoppable KZ on an Android emulator (tx `37dad241…0019`, block 4763020), one paid from a desktop wallet with the memo intact (tx `9f76e7ed…3817`, block 4762687): [docs/LIVE_PAYMENT.md](docs/LIVE_PAYMENT.md) |
| A tool other developers can use | the vector suite and adapter protocol (`python -m zip321 conformance -- <adapter>`); [docs/CONFORMANCE.md](docs/CONFORMANCE.md): the vectors run against the `zip321` Rust crate, Unstoppable Wallet's parser and two npm packages, with every mismatch sorted into "breaks a MUST of ZIP 321", "misses a SHOULD" and "our stricter reading" |
| Errors people can understand | `python -m zip321 lint <uri> --lang en\|ru\|kk`: every problem in a link, with the ZIP 321 section and the rule it breaks; the same texts on the web page |
| Privacy and security | offline, `connect-src 'none'`, nothing stored; memo visibility explained; strict parsing (`req-`, memos, amounts) and property-based fuzzing: [docs/FUZZING.md](docs/FUZZING.md) |
| Code and documentation | this README, `docs/`, tests for every module, honest limits in §7 |
| Found and fixed in the ecosystem | [docs/FINDINGS.md](docs/FINDINGS.md): a ledger of what the vectors found in other parsers and in this kit, each with a reproduction. Example: Unstoppable Wallet read `amount=1%30` as 10 ZEC; fix proposed upstream, open: [horizontalsystems/unstoppable-wallet-android#10080](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10080). Our vectors found 17 ZIP 321 MUST violations in that wallet's parser; all 17 are fixed in our fork, Unstoppable KZ (100/147 before, 127/147 and 0 MUST after: [docs/CONFORMANCE.md](docs/CONFORMANCE.md)) |

## 1. Team
- Name: Begzat (GitHub: `waynescript1-ctrl`)
- Role: design, implementation, tests, documentation

## 2. Project Description
- **What problem does your project solve?**
  ZIP 321 payment links (`zcash:ADDRESS?amount=...&memo=...`) are how shops,
  invoices and donation pages ask for a payment. Wallets parse them in very
  different ways. While patching Unstoppable Wallet we found that it dropped the
  memo of a payment link and accepted links with unknown `req-` parameters,
  which ZIP 321 says must be rejected. Fixing that meant handling a list of
  easy-to-miss cases: unpadded base64url memos (padding, `+` and `/` must fail),
  the 512-byte limit, memos for transparent addresses, repeated parameters, keys
  without values, empty recipients, `paramindex` multi-payment requests, and
  strict amount formats. A wallet that gets these wrong can drop a memo, pay only
  one of several requested payments, or read a different amount than intended. There was no shared, machine-readable test suite to check a parser
  against, and no simple offline tool that tells a merchant *why* a link is wrong.
- **Who is it for?**
  1. Wallet and SDK developers: run 147 conformance vectors against their own
     parser through a tiny stdin/stdout adapter, in any language.
  2. Merchants, donation pages and developers who need to generate correct
     links and QR codes (CLI, Python API, or the web page).
  3. Anyone who received a payment link and wants to see what it asks for.
- **How does it work?**
  - `zip321/` (Python 3.11+, standard library only) implements the ZIP 321 grammar
    and semantics exactly, plus the address formats it refers to: Base58Check
    transparent addresses (t1, t3, tm, t2), Sapling (Bech32), Unified Addresses
    (Bech32m + F4Jumble, full ZIP 316 structure checks, receivers listed),
    TEX addresses (ZIP 320). Sprout is rejected as the ZIP requires. Every
    rejection has a precise error code (30 codes) and an explanation.
  - `zip321/vectors/zip321-vectors.json` holds 147 vectors (45 valid, 102 invalid)
    with the expected payments or the expected error code and a one-line reason.
    `python -m zip321 conformance -- <your adapter command>` runs them.
  - `web/` is a static page: generator (several recipients, live per-field
    validation, QR, SVG download, "open in wallet"), validator with examples,
    and a "Who sees what" privacy note. It uses `web/zip321.js`, a line-by-line
    JavaScript port of the library that passes the same vectors with the same
    error codes and the same offending parameter.

  Where the ZIP leaves room, both implementations read it the same way: [docs/INTERPRETATION.md](docs/INTERPRETATION.md).

## 3. Zcash Integration
- **How does your project use or contribute to Zcash?**
  It is developer infrastructure for Zcash payment requests: a reference-grade
  parser/builder, a conformance suite for wallet parsers, and a merchant-facing
  link and QR generator. It grew out of contributions to an existing wallet:
  [unstoppable-wallet-android#10080](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10080)
  (ZIP 321 memo/label/message, strict `req-`, transparent-memo and duplicate checks)
  and [#10081](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10081)
  (removes a dead memo decoder whose ZIP 302 check could never be true). Both
  are open. Every case from them is a vector here (tag `unstoppable-pr`, 56 vectors),
  so the same checks can be run against any other wallet.

  Spec finding: the third "valid" example in ZIP 321 (two `req-asset` payments)
  is not valid as published. `req-asset.1` is 99 characters long; a 75-byte
  version-0 asset needs 100, and the string has non-zero unused bits, so it is
  not canonical unpadded base64url. Decoded, it would also not be the 250 000
  units the text describes. The kit keeps the published URI as an invalid vector
  (`zip-valid-assets-as-published`, tag `erratum`) and adds a corrected one
  (`zip-valid-assets-fixed`). The fix is proposed upstream:
  [zcash/zips#1604](https://github.com/zcash/zips/pull/1604) (open). The ZIP's asset examples also use placeholder
  Unified Addresses with invalid checksums; those two vectors are skipped by
  default and run with address checks off via `--include-placeholders`.
- **Which Zcash tools, libraries or protocols does it use?**
  ZIP 321 (payment request URIs), ZIP 316 (Unified Addresses, F4Jumble,
  revision 0 and the revision 2 draft `zu`/`tu` prefixes), ZIP 320 (TEX
  addresses), ZIP 173 (Bech32 rules), ZIP 227 (asset identifiers, as used by
  `req-asset`), Zcash protocol spec §5.6 (address encodings). All encodings are
  implemented from the specifications; correctness is checked against the official
  [zcash-test-vectors](https://github.com/zcash/zcash-test-vectors) for F4Jumble
  (8 vectors) and Unified Addresses (60 vectors, decoded and re-encoded byte for
  byte), and against the example addresses in ZIP 320 and ZIP 321.
  No Zcash node, network access or wallet SDK is needed.
- **What information remains private, if applicable?**
  Nothing is sent anywhere: the CLI and the page work fully offline. The page has
  a Content-Security-Policy with `connect-src 'none'`, loads no external
  resources and stores nothing (no cookies, no localStorage); the headless browser
  test fails if the page makes any non-file request.
  What a payment link itself reveals is explained to the user on the page and on
  `make`: the link is public, and the memo in it is readable by anyone who sees
  the link or QR, even though it is encrypted on-chain when it goes to a shielded
  address. Transparent recipients cannot receive a memo (enforced), and the page
  says that shielded addresses hide amount and memo on-chain while transparent
  ones do not, and recommends a fresh address per customer or invoice.
- **Who can access this information, if applicable?**
  Only the person running the tool. A generated link is visible to whoever it is
  shared with; on-chain visibility then depends on the address type (see above).

## 4. Installation
- Prerequisites: Python 3.11 or newer. Optional: Node.js 20+ (for the JavaScript
  cross-check tests), Chrome/Chromium/Edge (for the headless page test).
- Dependencies: none at runtime. `pytest` for the tests. The QR encoder is
  vendored (see `zip321/_vendor/NOTICE.md`).
- Installation steps:
  ```sh
  git clone https://github.com/waynescript1-ctrl/zip321-kit && cd zip321-kit
  python -m pip install -e ".[test]"      # or just run from the checkout, nothing to install
  ```
  Or install it straight from GitHub (it is not on PyPI); this puts a `zip321` command on the PATH:
  ```sh
  python -m pip install git+https://github.com/waynescript1-ctrl/zip321-kit
  zip321 lint "zcash:tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU?amount=1%30" --lang en
  ```

## 5. Running the Project
- Configuration requirements: none.
- Commands to run the project:
  ```sh
  # web page: open the file in a browser, offline
  web/index.html

  # build a link and its QR code (URI on the first line, then the SVG)
  python -m zip321 make --to ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez \
      --amount 0.1 --memo "Order 42" --label "Coffee shop" --svg qr.svg
  #   --terminal draws the QR in the terminal, --network main|test rejects the other network,
  #   --png [file] writes a PNG (standard library only), --shielded-only refuses transparent recipients

  # QR code of an existing link (validated first): PNG named zcash-payment-<hash>.png, SVG, or terminal
  python -m zip321 qr "zcash:ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez?amount=0.1" --png

  # shielded only: flag t-addresses, TEX and Unified Addresses with a transparent receiver (ZIP 316), exit 1
  python -m zip321 parse --shielded-only "zcash:t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC?amount=1"

  # check and explain a link
  python -m zip321 parse "zcash:t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC?amount=1&memo=SGk"
  #   error: MEMO_ON_TRANSPARENT in 'memo'
  #     A memo was attached to a transparent address. Transparent addresses cannot receive memos.

  # list every problem in a link, with the ZIP 321 section (en, ru or kk)
  python -m zip321 lint --lang ru "zcash:t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC?amount=1,5&memo=SGk&req-x=1"
  #   3 проблем(ы) найдено
  #   1. INVALID_AMOUNT in 'amount'  [ZIP 321, ZEC Transfer Amount] ...

  # compare a link with a trusted invoice: exit 0 = matches, 1 = differs or invalid link, 2 = unusable invoice
  python -m zip321 check-invoice "<zcash: link>" --invoice invoice.json --lang kk   # --json for machines
  #   invoice.json: {"network": "test", "payments": [{"address": "...", "amount": "1.5",
  #                  "memo": "Order 42", "label": "Coffee shop"}]}
  #   amounts are strings (JSON numbers are not exact); memo and label are compared only when given;
  #   addresses are equal only byte for byte: a Unified Address is NOT equal to its own receivers
  #   or to another UA that shares one (anyone can wrap your receiver with their own Orchard receiver)

  # inspect an address (kind, network, UA receivers)
  python -m zip321 address u1l8xunezsvhq8fgzfl7404m450nwnd76zshscn6nfys7vyz2ywyh4cc5daaq0c7q2su5lqfh23sp7fkf3kt27ve5948mzpfdvckzaect2jtte308mkwlycj2u0eac077wu70vqcetkxf

  # run the conformance vectors against any parser
  python -m zip321 conformance                                   # built-in Python parser
  python -m zip321 conformance -- python adapters/python_adapter.py
  python -m zip321 conformance --include-placeholders -- node adapters/node_adapter.js
  python -m zip321 conformance --only-tag unstoppable-pr --json -- <your adapter>
  ```
  Python API:
  ```python
  from zip321 import Payment, build, parse, Zip321Error
  uri = build(Payment("ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez",
                   amount_zat=10_000_000, memo="Order 42"))
  req = parse(uri, network="test")          # raises Zip321Error(code, detail, param)

  from zip321 import check_invoice
  report = check_invoice(uri, {"network": "test", "payments": [{"address": "...", "amount": "0.1"}]})
  report.ok, report.codes, report.to_json("ru")   # findings with kk/ru/en messages, side-by-side rows
  ```
  **Testing your own wallet parser.** Write an adapter that reads one URI from
  stdin and prints one JSON line: `{"ok": false, "error": "ANY"}` or
  `{"ok": true, "payments": [{"index": 0, "address": "...", "amount_zat": "10000000",
  "memo_hex": "...", "label": null, "message": null}]}`. Only `ok` is required;
  payment fields you print are compared, fields you omit are not. Error codes
  are reported as an agreement score, not as failures (`--strict-codes` to
  require them). `ZIP321_NETWORK` is set for the two network-context vectors.
  `adapters/python_adapter.py` and `adapters/node_adapter.js` are 20-line templates.

## 6. Testing
- Steps to test the project:
  ```sh
  python -m pip install -e ".[test]"
  python -m pytest -q
  python -m zip321 conformance --include-placeholders -- node adapters/node_adapter.js
  ```
- Expected results:
  - `pytest` ends with `N passed` and no failures: **622 passed, 0 skipped** at the commit that added this line
    (2026-12-20, Python 3.13.5, Windows 11, Node 20.19, with Chrome, Edge and OpenCV, every optional part
    present; `pip install opencv-python` for the QR-decode test); the count grows as tests are added. Also reproduced on Ubuntu 24.04 (Python 3.12, Node 18; the page test is
    skipped there without a browser). Without Node.js the 13 JavaScript tests are skipped; without a
    Chromium-based browser the page test is skipped; without OpenCV the two QR
    decode tests are skipped, without Pillow one PNG test is skipped.
  - What the tests cover, module by module: [docs/TESTING.md](docs/TESTING.md).
  - Conformance: `passed 145/145, failed 0, skipped 2` for the Python parser by
    default (the 2 skipped of the 147 vectors use the ZIP's placeholder addresses),
    `147/147` with `--include-placeholders`, the same for the Node adapter.
  - `.github/workflows/tests.yml` runs the same on Python 3.11, 3.12 and 3.13 with
    Node 20 and Chrome. Locally only Python 3.13 was run.

## 7. Project Limitations
- Incomplete features:
  - Sapling and Orchard receivers are checked for encoding, length and checksum,
    not for being valid curve points (that needs Jubjub/Pallas arithmetic; a
    wallet does it when it builds the transaction).
  - ZIP 316 revision 2 (`zu`/`tu`, address expiry metadata) is a draft; it is
    decoded and its rules are applied, but expiry is reported, not enforced
    (that needs the current block height or time).
  - `req-asset` is decoded (version 0, amount, 66-byte asset id) without checking
    the asset id's inner structure. Custom assets are not active on mainnet.
  - The web page builds links for ZEC amounts; `req-asset` links can be checked
    there but not generated (the Python API can build them).
  - No wallet integration beyond the "open in wallet" `zcash:` link.
  - `check-invoice` trusts the invoice it is given: it does not check who issued it (no signature). Its value is
    that the invoice comes through a second channel the attacker who swapped the QR does not also control.
- Known issues:
  - Case-insensitive parameter names follow the ABNF; some wallets treat names
    as case-sensitive. Those vectors are tagged `abnf-case` and can be skipped
    with `--skip-tag abnf-case`.
  - The adapter protocol starts one process per vector (about 2-3 s for all
    vectors with `-j 8`).
  - The suite has been run against the `zip321` Rust crate 0.11.0, Unstoppable
    Wallet's `AddressUriParser` and two npm packages
    ([docs/CONFORMANCE.md](docs/CONFORMANCE.md)); other wallets (Zashi, YWallet,
    Zingo) were not run. Those runs need Rust, a wallet build or npm and are not
    part of CI.

## 8. Existing work and AI assistance
- Everything in this repository was written during the Zcash Build Weekend,
  with AI assistance (Claude Code) for code, tests and documentation; the design,
  the choice of checks and the review are the author's.
- The two Unstoppable Wallet pull requests linked above are earlier work by the
  same author. They motivated the vector set; no code is shared with them.
- Third-party code: the QR encoder is Project Nayuki's QR Code generator library
  (MIT; `zip321/_vendor/qrcodegen.py` and `web/qrcodegen.js`, unmodified, license
  in the file headers). `tests/data/f4jumble.json` and `tests/data/unified_address.json`
  are from zcash-test-vectors (MIT, `tests/data/LICENSE-zcash-test-vectors`).
  Bech32, Base58Check, base64url, F4Jumble, SHA-256 and BLAKE2b (JavaScript) are
  implemented here from their specifications.

License: MIT (see `LICENSE`).

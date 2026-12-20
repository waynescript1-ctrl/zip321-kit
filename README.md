# zip321-kit

[![tests](https://github.com/waynescript1-ctrl/zip321-kit/actions/workflows/tests.yml/badge.svg)](https://github.com/waynescript1-ctrl/zip321-kit/actions/workflows/tests.yml)

**Check a Zcash payment before the money moves, and after.** A strict ZIP 321 toolkit for wallet developers, shops and AI agents (Python library and CLI, an offline page in kk / ru / en, an MCP server): it refuses a bad `zcash:` link, checks the transaction a wallet built against it, and reads from the chain whether a refund really came.

**Try it in 30 seconds:** open [zip321-kit.pages.dev](https://zip321-kit.pages.dev/) (works offline, one file: [`dist/zip321-kit.html`](dist/zip321-kit.html)), or install from GitHub (Python 3.11+, no dependencies):
```sh
pip install git+https://github.com/waynescript1-ctrl/zip321-kit
zip321 check-invoice "zcash:?address=tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU&amount=0.9&label=Coffee%20shop&address.1=tmH13Jfv1yrb7GzevhvMaYS61VPLxw8e8Yk&amount.1=0.1" --invoice docs/invoice-example.json
```
A swapped QR that keeps the 1 ZEC total but quietly adds a second recipient (the invoice file is in a clone):
```
✗ DOES NOT MATCH the invoice — do not pay
  ✗ Line 1: the invoice asks 1 ZEC to tmEZhbWHTpdK…FwovpU, the link asks 0.9 ZEC.
  ✗ The link adds a recipient that is not on the invoice: 0.1 ZEC to tmH13Jfv1yrb…w8e8Yk.
  ✗ The total is the same (1 ZEC), but who gets what is different. A check of the total alone would let this link through.
```

**Proof, with the run files**
- **Differential fuzz:** 10 000 generated links through 8 parsers: 103 findings in the others (wrong amount, wrong recipient, accepted invalid), 0 in zip321-kit ([run](docs/runs/fuzz-2026-12-20.txt)). Conformance: `passed 145/145`; the vectors found 17 broken ZIP 321 MUST rules in Unstoppable Wallet's parser, 0 after our fix ([PR #10080](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10080), open).
- **Refunds read from the chain, live on testnet:** `refund-check` answered `REFUNDED`, `SHORT` and `WRONG_ADDRESS` for three real refunds ([run](docs/runs/refund-check-2026-12-20.txt)); an agent through the MCP server took 14 payment requests, refused 10 and paid 4 with real TAZ ([run](docs/runs/mcp-agent-x10-2026-12-20.txt)).
- **Key leaks:** `keyscan` found 111/111 generated seed-phrase and key leaks and flagged 0/119 look-alikes ([run](docs/runs/keyscan-bench-2026-12-20.txt)).

**Category:** VI Developer Tools & Infrastructure ([what the category asks and where it is](#category-vi-what-the-category-asks-and-where-it-is)) · [Existing work and AI assistance](#9-existing-work-and-ai-assistance) · Docs: [FINDINGS](docs/FINDINGS.md) · [CONFORMANCE](docs/CONFORMANCE.md) · [GUARD](docs/GUARD.md) · [TXCHECK](docs/TXCHECK.md) · [REFUND](docs/REFUND.md)

**More checks you can run:** `python -m zip321 scenarios` runs 15 attacks on a payment flow (a lookalike or homoglyph address, the amount twice, a hidden second recipient, a seed phrase in the memo, a transaction built for another payee, a short refund, a refund sent to someone else) on saved real testnet transactions, offline; the last line is `15/15 PASS`. On mainnet, read-only, `python -m zip321 monitor --consensus --network main --explorer "main=https://api.mainnet.cipherscan.app/api/block/{height}"` asked the eight default public lightwalletd servers and the CipherScan API for block 3696269: 3 independent sources, one hash, one server 11,272 blocks behind, so it ends with `PROBLEM` and exit code 1 while that server lags; without `--explorer` it reports 2 sources ([run](docs/runs/consensus-mainnet-2026-12-20.txt)). Live refund txids: [`9be9a2a6…8866`](https://testnet.cipherscan.app/tx/9be9a2a6ce1ab72963431483e20614e8dc9b0de61bdb4f4063c31b813a908866) `REFUNDED`, [`76c5f488…0801`](https://testnet.cipherscan.app/tx/76c5f488b9dc46551ae79f19439c43eecf5a6797c6df8e1bdaf89385b7c00801) `SHORT`, [`05c4a723…2f63`](https://testnet.cipherscan.app/tx/05c4a72385876e394e01299192fea0187b87d5569daf72d00a7074b57fc12f63) `WRONG_ADDRESS`. Every parser we ran: [table](#what-the-vectors-found-in-real-parsers); the malformed value the vectors found in the ZIP itself: [zcash/zips#1604](https://github.com/zcash/zips/pull/1604).

---

![Looping preview: the offline page refuses a dangerous zcash: payment link and says why, the payment guard for AI agents answers DENY to poisoned requests and ALLOW to the honest invoice, and the Chrome extension marks each zcash: link on a page OK or BAD](docs/screens/preview.gif)

**Check a Zcash payment link before anyone pays.** A strict ZIP 321 toolkit: build and check `zcash:` payment
links and QR codes (Python library and CLI, an offline web page in kk / ru / en), and a conformance suite of
147 vectors that runs against any wallet's parser, in any language, with one command.

**Live:** [zip321-kit.pages.dev](https://zip321-kit.pages.dev/) · the same page as one offline file:
[`dist/zip321-kit.html`](dist/zip321-kit.html) · Python 3.11+, no dependencies (on Ubuntu the command is `python3`, or `python` in a venv, see Quickstart).

## One link shows why

```
zcash:tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU?amount=1%30
```

A person reads **1 ZEC**. `%30` is a percent-encoded `0`, so a parser that decodes before it parses reads
**10 ZEC**. Unstoppable Wallet's parser did exactly that ([FINDINGS F2](docs/FINDINGS.md); fix in
[PR #10080](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10080), open). zip321-kit refuses
the link and says why: on the page ("Check a link", then **Try a dangerous link**) and in the terminal:

```sh
python -m zip321 lint "zcash:tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU?amount=1%30" --lang en
```

| | Create a link | Check a link: `amount=1%30` refused | Compare with an invoice: a missing zero |
|---|---|---|---|
| desktop | ![Create a link tab on a desktop: a testnet Sapling address, 0.1 ZEC, memo "Order 42", label "Coffee shop"; the QR code and the ZIP 321 link appear on the right with Copy, Download QR and Open in wallet buttons](docs/screens/create-desktop.png) | ![Check a link tab on a desktop after Try a dangerous link: the link with amount=1%30 is marked Invalid link, percent-encoding is not allowed in amount, with the note that a parser decoding %30 first reads 10 ZEC](docs/screens/check-dangerous-desktop.png) | ![Compare with an invoice tab on a desktop: the invoice asks 0.0012 ZEC, the link asks 0.012 ZEC; the page says the link does not match, do not pay, and that it looks like a misplaced decimal point, 10 times more](docs/screens/invoice-desktop.png) |
| phone | ![The same Create a link screen on a 390 px wide phone: QR code, the link and the buttons stacked in one column](docs/screens/create-phone.png) | ![The same dangerous link on a phone: Invalid link, percent-encoding is allowed only in label, message and unknown parameters, where: amount](docs/screens/check-dangerous-phone.png) | ![The same invoice check on a phone: Line 1 asks 0.0012 ZEC, the link 0.012 ZEC, misplaced decimal point, 10 times more; count the zeros before paying](docs/screens/invoice-phone.png) |

Made headless from `web/index.html` by `node --experimental-websocket tools/screenshots.js <chrome-or-edge>`
(desktop 1366×900, phone 390×844 at 2×).

## What the vectors found in real parsers

The same 147 vectors, run through each parser's own code ([docs/CONFORMANCE.md](docs/CONFORMANCE.md); the
outcome of every vector is recorded under `tools/conformance/`):

| parser | agrees with the vectors | ZIP 321 MUST rules broken |
|---|---:|---:|
| Unstoppable Wallet `AddressUriParser`, before → after our fix (fork: Unstoppable KZ) | 100 → **127**/147 | 17 → **0** |
| `zip321` crate 0.11.0 (librustzcash), and zcash-devtool built on it; Zingo parses links with this version | 132/147 | 3 |
| `zip321` crate 0.9.0, the build the Kotlin and Swift wallet SDKs pin in their `Cargo.lock` | 130/147 | 4, also accepts a Sprout address |
| `org.zecdev:zip321` 1.0.2, the parser Zodl Android calls (run without the app's address validator) | 115/147 | 11, reads `amount=1e3` as 1000 ZEC |
| `zcash-zip321` 0.1.1 (npm) | 145/147 | 0 |
| `@z-labs/zip321` 0.1.1 (npm) | 83/147 | 39 |
| create-zcash-app's SDK `@zcash-app/sdk` 0.1.0-alpha.12 (npm), `parsePaymentRequest` | 36/147 | 76, reads `amount=1%30` as 10 ZEC ([F11](docs/FINDINGS.md)) |
| a 20-line parser on `URLSearchParams`, the quick way ([`adapters/naive_adapter.mjs`](adapters/naive_adapter.mjs)) | 63/145 | reads `amount=1%30` as 10 ZEC |

The other way round: on [ZecDev's shared corpus](https://github.com/zecdev/zcash-zip321-test-vectors), 51 vectors
written by others for the Swift and Kotlin ZIP 321 libraries, zip321-kit agrees on 48/51, and the three differences
are open questions of the ZIP text, each explained ([CONFORMANCE.md](docs/CONFORMANCE.md#an-outside-corpus-zecdev-zcash-zip321-test-vectors)).
TEX addresses (ZIP 320): [cryppit's community vectors](https://github.com/cryppit/zcash-tex-vectors), 33 cases plus 2
optional `texregtest` ones, agree 33/33 with both our parsers ([CONFORMANCE.md](docs/CONFORMANCE.md#tex-addresses-cryppit-zcash-tex-vectors-zip-320)).
The vectors also found a malformed value in the ZIP 321 text itself ([zcash/zips#1604](https://github.com/zcash/zips/pull/1604), open).
Every finding with a reproduction: [docs/FINDINGS.md](docs/FINDINGS.md).

Next to Z-Lens, another ZIP 321 checker: its parser (commit `d72dd7a`) passes 137/147 of our vectors (valid accepted 38/45, invalid rejected 99/102); the ten differences and what each tool has that the other lacks: [COMPARISON.md](docs/COMPARISON.md#next-to-z-lens), run log [zlens-2026-12-20.txt](docs/runs/zlens-2026-12-20.txt).

### Differential fuzz: one generated corpus through every local parser

```sh
python -m zip321 fuzz --n 10000 --seed 321 --json docs/runs/fuzz-2026-12-20.json
```

Generates valid and invalid links from ZIP 321 pieces with real addresses (duplicate and case-variant
parameters, indexes `.0` `.01` `.10000`, percent-encoding in names, amounts and memos, amounts at the
limits, memos on transparent and TEX addresses, 512/513-byte memos, `req-` parameters, other schemes),
runs them offline through this package, `web/zip321.js`, the npm parsers under `tools/conformance/js`,
the reference `zip321` crate 0.11.0 from librustzcash ([`tools/oracles/rust-zip321`](tools/oracles/rust-zip321),
`cargo build --release`) and `org.zecdev:zip321` 1.0.2, the parser Zodl Android calls
([`tools/oracles/kotlin-zip321`](tools/oracles/kotlin-zip321), `python tools/oracles/kotlin-zip321/build.py`),
and Zingo Mobile's own link parser `parseZcashURI` (zingo-mobile 3.1.1, TypeScript,
[`tools/oracles/zingo-mobile`](tools/oracles/zingo-mobile), `node tools/oracles/zingo-mobile/build.js <checkout>`,
bundled from a zingo-mobile checkout with the esbuild it ships). Only two imports are replaced: the React Native
state barrel (the three constants the parser uses come from Zingo's own files) and the address check, which in
the app calls zingolib natively; here the same rule (decodes, on the wallet's chain, no memo to transparent or
TEX) runs on this kit's address decoder. A parser that is not built is skipped and named under `not run`.
Every disagreement becomes a finding with its shortest link, each parser's answer and the impact (wrong amount, wrong recipient, accepted invalid, ...).
A fresh clone runs the Python and JavaScript copies of zip321-kit; the three npm parsers need `npm ci` in `tools/conformance/js`, the Rust and Kotlin oracles need their toolchains, the Zingo one node and a zingo-mobile checkout (`tools/oracles/`). Whatever is missing is listed under "not run". Same seed, same file. Run of 2026-12-20 ([txt](docs/runs/fuzz-2026-12-20.txt)):

```
fuzz: 10000 cases (7483 distinct), seed 321, 8 parsers
  zip321-kit (Python)                    accept  2454  reject  5029  crash 0
  zip321-kit (web/zip321.js)             accept  2454  reject  5029  crash 0
  zcash-zip321 0.1.1 (npm)               accept  2451  reject  5032  crash 0
  @z-labs/zip321 0.1.1 (npm)             accept  4154  reject  3329  crash 0
  @zcash-app/sdk 0.1.0-alpha.12 (npm)    accept  7483  reject     0  crash 0
  zip321 crate 0.11.0 (Rust)             accept  2647  reject  4836  crash 0
  org.zecdev:zip321 1.0.2 (Kotlin)       accept  2859  reject  4624  crash 0
  zingo-mobile 3.1.1 parseZcashURI (TypeScript) accept  1155  reject  6328  crash 0
cases where parsers disagree: 7199
findings: 103 (wrong_amount 7, wrong_recipient 13, accepted_invalid 59, wrong_memo 5, wrong_text 1, rejected_valid 10, verdict_split 8)
zip321-kit findings: none
```

Examples from [the report](docs/runs/fuzz-2026-12-20.json):

- `amount=99&amount=1` and `amount=1&amount=99` (1699 duplicate-amount links): rejected by us, `zcash-zip321`,
  `@z-labs/zip321`, the Rust crate (`DuplicateParameter`) and the Kotlin library; `@zcash-app/sdk` accepts all
  968 distinct ones and picks one amount.
- The Rust crate, against ZIP 321: it accepts `zcash:` with no payment at all, a mainnet and a testnet address in
  one request, and a truncated escape (`label=Shop%2` comes back as the label `Shop%2`); it rejects a valueless
  optional parameter (`&flag`), which the grammar allows.
- Not settled by the grammar, Rust and us apart: `AMOUNT=1` is 1 ZEC for us (ABNF literals are
  case-insensitive) and no amount for Rust and Kotlin, which read it as an unknown parameter, so
  `amount=1&amounT=99` is a duplicate for us and 1 ZEC for them; `ZCASH:` (scheme in capitals, RFC 3986 says
  schemes are case-insensitive) is accepted by us and rejected by Rust; `amount=0` to a `t1` address is
  accepted by us and refused by Rust (`ZeroValuedTransparentOutput`, a consensus rule, not a ZIP 321 one).
- The Kotlin library accepts `amount=+1`, padded memos, mixed-case Sapling addresses and `label=Coffee shop`
  (label cut to `Coffee`), and refuses index 9999 (`TooManyPayments`).
- Zingo Mobile's `parseZcashURI` rejects every duplicate parameter and every memo to a transparent or TEX
  address. Against ZIP 321 it percent-decodes everything: `%61mount=1` is read as 1 ZEC,
  `amount=1%30` as 10 ZEC and `t1...%43` as the address `t1...C` (112 links), and it takes
  `label=Coffee shop` with a raw space (120). It refuses 512-byte memos (its limit is 511), unknown optional
  parameters such as `order=42` and `&flag`, and, by design, any link with more than one payment
  (1125 links). A memo that is not UTF-8 is turned into text, so the bytes it would send differ
  (`wrong_memo`, 76 links). It reads `#amount=99` as a fragment and pays 1 ZEC.

The kit gives the answer ZIP 321 requires on every case the grammar settles
(`tests/test_fuzz_differential.py`). Unstoppable's `AddressUriParser` takes one link per JVM start and is
not in the fuzz; its vector results are in the table above. CI use of `check-invoice`:
[docs/CI.md](docs/CI.md).

## Test your own parser

Wrap your parser in an adapter: it reads one URI on stdin and prints one JSON line, `{"ok": false}` or
`{"ok": true, "payments": [...]}` (fields in section 5). Then:

```sh
python -m pip install .                          # in a clone of this repository (see Quickstart)
zip321 conformance -- node my_adapter.mjs        # any command: java -cp …, ./target/release/x, python a.py
zip321 conformance --json -- node my_adapter.mjs > my-parser.json
```

Start from [`adapters/naive_adapter.mjs`](adapters/naive_adapter.mjs) (replace `naiveParse()` with a call to your
parser) or [`adapters/python_adapter.py`](adapters/python_adapter.py). Real adapters for Rust, Kotlin and npm
parsers are in [`tools/conformance/`](tools/conformance/).
`pip install git+https://github.com/waynescript1-ctrl/zip321-kit` installs the same `zip321` command without a clone.

## For AI agents

An agent that pays reads untrusted invoices and pages. `python -m zip321 guard "<zcash: link>" --policy policy.json`
answers **ALLOW** or **DENY** with reasons, failing closed: payees allowlisted by receiver, lookalike addresses,
de-shielding, hidden extra recipients, limits per payment and per day, seed phrases or keys in the memo, replays.
`python -m zip321 mcp --policy policy.json` offers the same as an MCP tool, `check_payment_request`, for Claude Code or
Claude Desktop (standard library only, no API key). `python tools/guard_demo.py` runs a poisoned café invoice through
it: lookalike address, hidden second recipient, seed phrase in the memo and de-shielding are denied, the honest link
(the one paid on testnet in [LIVE_PAYMENT.md](docs/LIVE_PAYMENT.md) §1) is allowed. Rules, wiring and limits: [docs/GUARD.md](docs/GUARD.md).

`python -m zip321 txcheck --tx @tx.hex --uri "<zcash: link>" --ufvk @wallet.ufvk.txt` then checks the transaction the
wallet built from that request, before broadcast: it opens each Orchard/Ironwood output with the payer's viewing keys,
recomputes its note commitment (Sapling outputs too, pure Python Jubjub), and answers **MATCH** or **MISMATCH** on recipients, amounts, memos, extra outputs,
network and the ZIP 317 fee (MCP tool `check_transaction`). Live on testnet a transaction built for another payee was
refused and never sent; the one built for the request was checked and sent
([`39e73c6f…9421`](https://testnet.cipherscan.app/tx/39e73c6f7a520c3aab876b8a9c4c484bd01f3e9cf923e68cf4909028b1e69421)).
How, evidence, limits: [docs/TXCHECK.md](docs/TXCHECK.md).
After a refund, `python -m zip321 refund-check --request "<refund link>" --txid <txid> --ufvk @customer.ufvk.txt`
answers **REFUNDED**, **SHORT**, **WRONG_ADDRESS**, **NOT_FOUND** or **PENDING** from the chain (read by txid from a
public lightwalletd, no node) and the customer's viewing key, with what to ask the provider (MCP tool `check_refund`).
Live on testnet: a full refund ([`9be9a2a6…8866`](https://testnet.cipherscan.app/tx/9be9a2a6ce1ab72963431483e20614e8dc9b0de61bdb4f4063c31b813a908866), PENDING at once, then REFUNDED),
a short one ([`76c5f488…0801`](https://testnet.cipherscan.app/tx/76c5f488b9dc46551ae79f19439c43eecf5a6797c6df8e1bdaf89385b7c00801), SHORT) and one to another wallet
([`05c4a723…2f63`](https://testnet.cipherscan.app/tx/05c4a72385876e394e01299192fea0187b87d5569daf72d00a7074b57fc12f63), WRONG_ADDRESS with the provider's viewing key).
Sapling refunds are read too (trial decryption with the Sapling viewing key, checked against the official
zcash-test-vectors); no live Sapling refund could be sent on testnet, see
[docs/REFUND.md](docs/REFUND.md#sapling-refunds), with a comparison to Refund Desk.
Live on testnet: `python tools/mcp_agent.py`, a code agent (deterministic, no model), took 14 payment requests through
the MCP server and refused 10 (not allowlisted, lookalike, over the limit, hidden second recipient, address in the
memo, mainnet address, replay, seed phrase, de-shielding, broken link) and paid 4 with real TAZ, each txid confirmed:
[docs/runs/mcp-agent-x10-2026-12-20.txt](docs/runs/mcp-agent-x10-2026-12-20.txt); `tests/test_mcp_agent.py` replays
the same decisions.

The same idea in use, live: in [ashyq-qor](https://github.com/waynescript1-ctrl/ashyq-qor), a program with nobody at
the keyboard bought a paid report over HTTP 402 on testnet. Before paying it checks the quote the way this guard checks
a link: amount within its spending cap, the ZIP 321 link naming exactly the quoted address, amount and memo, a shielded
address of the expected network. On that server it first refused a quote above a lower cap (dry run, nothing paid),
then paid tx [`91132231…93ff`](https://testnet.cipherscan.app/tx/91132231df275e12088b81ac406b4391cb3d42567185a3b602a2454b125c93ff)
and checked the delivered report's hash against the receipt, 45.8 s in all
([buyer-agent-testnet.txt](https://github.com/waynescript1-ctrl/ashyq-qor/blob/main/docs/runs/buyer-agent-testnet.txt)).
Since 20.12 that buyer also imports this kit's guard (`--guard`): live on testnet the guard said ALLOW on the quoted link,
the buyer paid tx [`4677ae4c…0b2a`](https://testnet.cipherscan.app/tx/4677ae4c0742176cd2d75ac8eea28f8af516d003139a6c215bb0ecb9cfab0b2a),
and with another payee the guard said DENY NOT_ALLOWLISTED and nothing was paid
([buyer-guard-2026-12-20.txt](https://github.com/waynescript1-ctrl/ashyq-qor/blob/main/docs/runs/buyer-guard-2026-12-20.txt)).
The earlier run (`91132231…`) used ashyq-qor's own checks only.

**Wallet behavior (from appliedzcash.com, CC0).** `lint`, `guard` and `privacy` also say what real wallets do with a
valid link: a multi-payment link that Zodl Android 3.19.0–3.21.2 reviews as payment 1 but sends in full
(`WALLET_HIDDEN_PAYMENT`, a guard warning for the agent), wallets that read payment 1 only or refuse it, an address only in
`address=` (Unstoppable ignores it, Edge refuses), a memo that is not one line of printable ASCII. Table with tested
(Nov 2026) and source-only rows: [docs/WALLET_BEHAVIOR.md](docs/WALLET_BEHAVIOR.md).

## Quickstart (under a minute)

**Get it.** Python 3.11+, nothing to install: the virtual environment only makes `python` the same command everywhere.

Ubuntu / Debian / macOS:
```sh
git clone https://github.com/waynescript1-ctrl/zip321-kit.git
cd zip321-kit
python3 -m venv .venv && . .venv/bin/activate   # "ensurepip is not available": sudo apt install python3-venv
python -m zip321 conformance
```

Windows (PowerShell or cmd, one line at a time):
```
git clone https://github.com/waynescript1-ctrl/zip321-kit.git
cd zip321-kit
py -m venv .venv
.venv\Scripts\activate
python -m zip321 conformance
```
If PowerShell says running scripts is disabled, run `Set-ExecutionPolicy -Scope Process Bypass` and activate again. All commands below assume the activated environment.

1. **Make a link.** Open [zip321-kit.pages.dev](https://zip321-kit.pages.dev/) or `web/index.html` (double-click; works
   offline). In "Create a link", enter an address, an amount and a memo: the link and its QR code appear and are
   checked as you type (PNG / SVG download, "open in wallet"). In the terminal:
   `python -m zip321 make --to ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez --amount 0.1 --memo "Order 42" --terminal`
   (a testnet example address; put yours in its place).
2. **Check a link.** "Check a link" on the page, or in the terminal (`--lang ru` or `--lang kk` for Russian or Kazakh):
   ```sh
   python -m zip321 lint "zcash:t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC?amount=1,5&memo=SGk&req-x=1" --lang en
   ```
   Exit code 1 and every problem, each with its ZIP 321 section. The link from step 1 passes (exit code 0):
   `python -m zip321 lint "zcash:ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez?amount=0.1&memo=T3JkZXIgNDI" --lang en`.
3. **Compare a link with the invoice** (a swapped QR that keeps the 1 ZEC total but adds a recipient):
   ```sh
   python -m zip321 check-invoice "zcash:?address=tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU&amount=0.9&label=Coffee%20shop&address.1=tmH13Jfv1yrb7GzevhvMaYS61VPLxw8e8Yk&amount.1=0.1" --invoice docs/invoice-example.json
   ```
   Exit code 1 and three lines: the amount differs, an extra recipient, same total with a different split. The page has the
   same check in its third tab, with one-click examples.
4. **Run the conformance table** (147 vectors against the built-in parser, 2 of them with the ZIP's placeholder addresses skipped unless `--include-placeholders`):
   ```sh
   python -m zip321 conformance
   ```

| What is proven | What is not |
|---|---|
| These links mean exactly the amounts, memos and recipients shown, per ZIP 321: checked by 147 vectors and the official zcash-test-vectors (F4Jumble, Unified Addresses). | That the wallet **you** use parses a link the same way. Run the conformance against it. |
| A link built by this kit was scanned as a QR code by a mobile wallet, Unstoppable KZ on an Android emulator, and paid on testnet: tx [`37dad241…0019`](https://testnet.cipherscan.app/tx/37dad24120f0c1317638b22f7958204b90a239588590ec3d637a3f5a96b50019), block 4763020, memo `AQ1\|auyl-mektep\|115X5DVS\|path live: one donation` ([docs/LIVE_PAYMENT.md](docs/LIVE_PAYMENT.md) §2; the whole path in [ashyq-qor PATH_LIVE.md](https://github.com/waynescript1-ctrl/ashyq-qor/blob/main/docs/PATH_LIVE.md)). An earlier link was paid from a desktop wallet with the memo arriving byte for byte: tx [`9f76e7ed…3817`](https://testnet.cipherscan.app/tx/9f76e7ed02d46e7eb6901926d2b4aaf52960d4c2c45a2acec072cfa5bce23817), block 4762687. | A physical phone: the mobile payment ran on an emulator. Zashi and YWallet were not run. Two payments by wallet apps, testnet only; the MCP agent paid 4 more ([log](docs/runs/mcp-agent-x10-2026-12-20.txt)). |
| Addresses are checked for encoding, length, checksum and network. | Who owns an address, or that it is a valid curve point: no network checks are made. |

Pitfalls we ran into, each with a vector: [docs/GOTCHAS.md](docs/GOTCHAS.md).

Feature by feature next to another ZIP 321 tool, with the test for each row: [docs/COMPARISON.md](docs/COMPARISON.md).


## Check it yourself: command → what you should see

From the activated environment (Quickstart). Each line was run on Windows 11, Python 3.13; exit codes in brackets.

| command | what you should see |
|---|---|
| `python -m zip321 conformance` | `passed 145/145, failed 0, skipped 2` [0], in under a second |
| `python -m zip321 lint "zcash:tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU?amount=1%30" --lang en` | `1 problem(s) found`, `PERCENT_NOT_ALLOWED in 'amount'` with the ZIP 321 section [1] |
| the `check-invoice` command in Quickstart step 3 | `✗ DOES NOT MATCH the invoice — do not pay`, then the amount line and the extra recipient [1] |
| `python tools/guard_demo.py` | every step `[ok]`, last line `all verdicts as expected` [0] |
| `python tools/conformance/tex/run_tex.py` | 35 lines, last `agree 33/33, optional 2 not counted` [0] |
| `python -m zip321 conformance --vectors tools/conformance/zecdev/zecdev-vectors.json` | `passed 48/51, failed 3, skipped 0` [1]: the three open questions in [CONFORMANCE.md](docs/CONFORMANCE.md#an-outside-corpus-zecdev-zcash-zip321-test-vectors) |
| `python -m zip321 scan docs` | last line `10 secret(s) or viewing key(s), 524 exposure(s)` [1]; no key or phrase is printed back. The 10: four `VIEWING KEY` findings, the testnet viewing keys in `docs/live/` (`kitrecv`, `refund-customer`, `refund-provider`, `txcheck-payer`), published on purpose so anyone can check the live payments; four `SECRET: seed phrase in a payment link's memo`, the planted attack memo of the guard demo in `docs/guard/poisoned-invoice.json`, `docs/guard/agent-requests.json`, its run log `docs/runs/mcp-agent-x10-2026-12-20.json` and scenario S08 of `docs/SCENARIOS.md` (made-up words, not a valid BIP 39 phrase, no wallet behind them); and two false positives in `docs/runs/zlens-2026-12-20.txt`, where result lines such as PASS amount-valid-50 are runs of BIP 39 words. The 524 exposures are the addresses, links and readable memos of the examples and run logs (416 of them are the generated links of the fuzz report `docs/runs/fuzz-2026-12-20.*`) |
| `python -m zip321 privacy "zcash:t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC?amount=1"` | `transparent address: once paid, the address, the amount and the sender's transparent inputs are public on chain` [0] |
| `python -m zip321 walletconnect "zcash:zs1mrhc9y7jdh5r9ece8u5khgvj9kg0zgkxzdduyv0whkg7lkcrkx5xqem3e48avjq9wn2rukydkwn?amount=0.1"` | JSON with `"method": "zcash_transfer"`, `"to"`, `"amount": "0.1"` [0] |
| `python -m zip321 scenarios` | 15 tricky questions (swapped address, homoglyph, amount twice, negative or huge amount, other network, hidden recipient, seed in the memo, paid twice, transaction not matching the link, unconfirmed, short or misdirected refund), each `PASS`, last line `15/15 PASS` [0] |
| `python -m pytest -q` (after `pip install -e ".[test]"`) | the count in §6, no failures [0] |

**Try to break it.** `python -m zip321 scenarios` runs 15 tricky questions as the same command lines a person would
type, on real testnet transactions, offline. Each question, the answer and its command: [docs/SCENARIOS.md](docs/SCENARIOS.md).

### Keys in the repository and its history: `keyscan`

A pre-commit / CI gate. It scans the working tree and, with `--history`, every blob reachable in git
history, for seed phrases (BIP 39 checksum checked), spending and viewing keys (Bech32/Bech32m checksum
checked), `xprv`/WIF/Sprout keys (Base58Check checked), the same wrapped in base64 or hex, and wallet files
by name. It prints file, line, commit, kind and a fingerprint, never the key, and exits 1 on any finding.
Hook and CI example: [docs/CI.md](docs/CI.md#keep-keys-out-of-the-repository-keyscan).

```
$ python -m zip321 keyscan . --history
0 finding(s) in the working tree and git history, 92 allowlisted in .zip321-keyscan-allow
```

The 92 are kept on purpose and listed by fingerprint, with the reason, in
[`.zip321-keyscan-allow`](.zip321-keyscan-allow): the testnet viewing keys published in `docs/live/` and
`zip321/vectors/scenarios/` so anyone can check the live payments, the official BIP 39 test vectors
(mnemonics and `xprv` root keys, no funds), the public `abandon ... about` test mnemonic and a textbook WIF
key in the tests, the BIP 39 word list itself (its first words happen to form a valid 12-word phrase), and
two false positives in code (`zip321/fuzz.py`, `tools/conformance/split.py`) where list words happen to pass
the 4-bit checksum. A key committed and later deleted is found only with `--history` (`tests/test_keyscan.py`).

`--format github` turns each finding into an `::error` annotation on the pull request line and
`--format sarif` feeds code scanning ([workflow](docs/CI.md#annotate-the-pull-request-lines---format-github-and---format-sarif));
`python -m zip321 mcp --keyscan-root .` gives AI coding agents the same check as an MCP `keyscan` tool
([docs/CI.md](docs/CI.md#for-ai-coding-agents-the-keyscan-mcp-tool)).

#### How many leaks it finds: `keyscan-bench`

`python -m zip321 keyscan-bench` generates 230 cases from a fixed seed (20261220) and scans each:
111 leaks made with this package's own encoders from random bytes on mainnet and testnet prefixes (no funds):
seed phrases of 12/15/18/21/24 words on one line, one word per line, in JSON, YAML, `.env`, a code comment,
base64 and hex; Sapling spending keys, Unified full and incoming viewing keys, Sapling viewing keys,
`xprv`/`tprv`, WIF (compressed and not), Sprout spending keys, in plain text, `.env`, JSON, YAML, TOML,
comments, base64 and hex; 7 wallet file names; 4 keys committed and then deleted. And 119 look-alikes that
must not count: every key kind with one character changed (checksum fails), list-word phrases with a failing
BIP 39 checksum, prose, list-word runs, public addresses and payment links, txids, hashes.

```
$ python -m zip321 keyscan-bench
zip321 keyscan-bench, seed 20261220: 230 generated cases
keyscan: 111/111 leaks found, 0/119 look-alikes flagged (false positives)
```

Per kind and class: [docs/runs/keyscan-bench-2026-12-20.txt](docs/runs/keyscan-bench-2026-12-20.txt).
gitleaks and trufflehog were not installed on the machine of this run, so the file has no column for them
(the bench runs them on the same cases when they are on PATH; it downloads nothing). Limits, said plainly:
the leaks are generated in the layouts the detectors were written for, so 111/111 shows the detectors work on
every kind and wrapping listed, not that no real leak can slip past; a run of 12 or more list words passes the
4-bit BIP 39 checksum by chance about once in 16 per window, which is why two such false positives in this
repository's own code sit in the allowlist above. `tests/test_keyscan_bench.py` reruns the bench and fails if
these numbers change.

## If it does not run

| symptom | fix |
|---|---|
| `python: command not found` (Ubuntu, macOS) | use `python3`, or activate the venv from Quickstart, which makes `python` work |
| `ensurepip is not available` when making the venv | `sudo apt install python3-venv`, then make the venv again |
| PowerShell: "running scripts is disabled on this system" | `Set-ExecutionPolicy -Scope Process Bypass`, then `.venv\Scripts\activate` again |
| `No module named zip321` | run from the repository folder (`cd zip321-kit`), or `python -m pip install -e .` |
| `SyntaxError` or `requires Python 3.11` | `python --version`; install 3.11 or newer (on Windows `py -3.12 -m venv .venv`) |
| Russian or Kazakh text shows as `???` in an old Windows console | `chcp 65001`, or use Windows Terminal; the CLI writes UTF-8 |
| `pytest` reports skipped tests | expected without Node.js, Chrome/Edge, OpenCV or Pillow; §6 lists what each one adds |
| the page shows nothing after a double-click | open `dist/zip321-kit.html` instead (one file); some browsers block local scripts in a folder opened from a zip |
| `npm install` fails in `tools/conformance/js` | only the outside-parser runs need it; use `npm install --ignore-scripts` with Node 18 or newer |

## Local development (Docker)

One image (`python:3.12-slim` with Debian's Node.js 18, runs as the non-root user `app`), four services in
`docker-compose.yml`:

```sh
docker compose run --rm test                         # the full pytest suite (the image's default command)
docker compose run --rm cli lint "zcash:t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC?amount=1,5"
docker compose run --rm cli monitor                  # any CLI command after `cli`
docker compose up site                               # the page on http://localhost:8000
docker compose run --rm -T mcp                       # the payment guard as an MCP server on stdio (demo policy)
```

Honest status: the image was **not built on the machine this was written on** (no Docker engine running
there). The `docker` job in [`.github/workflows/tests.yml`](.github/workflows/tests.yml) builds it with
`docker compose build`, runs the suite inside it, runs `conformance` and `lint` through the `cli` service,
fetches the page from the `site` service and checks the user id is not root.
[`tests/test_docker.py`](tests/test_docker.py) reads the Dockerfile, `.dockerignore`, the compose file and
that job and fails if they drift from this section. Inside the container there is no browser, so the page
and extension tests are skipped there, as on any machine without Chrome or Edge.

## One file, offline, and the demo

Download **`dist/zip321-kit.html`** (one file, 198 KiB; also at [zip321-kit.pages.dev/zip321-kit](https://zip321-kit.pages.dev/zip321-kit)) and open it in any browser:
the same three tabs as `web/index.html` (create a link, check a link, compare a link with an invoice), no network
requests (`connect-src 'none'`), and a Content-Security-Policy that lists the SHA-256 hash of every inlined script.
Rebuild it from `web/` with `python tools/build_single.py` (`--check` tells whether the committed copy is current; the
tests run that check and the headless page test on both pages).

- **Link to your video presentation:** [t.me/zcashkz/595/1741](https://t.me/zcashkz/595/1741)
- **Link to your application:** [zip321-kit.pages.dev](https://zip321-kit.pages.dev/), or offline: `web/index.html` or `dist/zip321-kit.html` (double-click).

## Part of a larger path

Zcash lets people stay private while what must be accountable can be proven. zip321-kit is the first step of
that path: a payment link that means exactly what it says, checked before anyone pays. It is one of five tools on
one path (zip321-kit, Unstoppable KZ, Zingo × ZNS, Ashyq Qor, Mör): [docs/ACCOUNTABLE_PRIVACY.md](docs/ACCOUNTABLE_PRIVACY.md);
every finding of the five, with before and after: [ashyq-qor.pages.dev/#/findings](https://ashyq-qor.pages.dev/#/findings).

![Path of one donation: payment link checked (zip321-kit), paid from a wallet in tenge terms (Unstoppable KZ), recipient name verified (Zingo × ZNS), fund books, votes, audit and paid AI report (Ashyq Qor), documents sealed with a proof (Mör)](docs/path-of-money.svg)

## Category VI: what the category asks and where it is

Category VI is Developer Tools & Infrastructure. One row per project idea (quoted word for word from the
[category page](https://buildz.cash/category/developer-tools-infrastructure) as it reads on 2026-12-20) and per
developer resource (named as on the page, described in short). "Not done" means not done here.

**Project ideas**

| the page says | in this repository |
|---|---|
| **Wallet compatibility.** Build a test suite comparing payment and address support across wallets. | 147 ZIP 321 vectors run through the code of seven outside parsers: the `zip321` crate (librustzcash, the version Zingo uses) and zcash-devtool on it, the crate build the Kotlin and Swift SDKs pin (0.9.0), Zodl Android's library `org.zecdev:zip321`, Unstoppable Wallet's parser, create-zcash-app's SDK, two npm packages ([table above](#what-the-vectors-found-in-real-parsers), [CONFORMANCE.md](docs/CONFORMANCE.md), [`tests/test_wallet_sdk_runs.py`](tests/test_wallet_sdk_runs.py)); a 10 000-link differential fuzz through 8 parsers, Zingo Mobile's own TypeScript `parseZcashURI` among them ([fuzz](#differential-fuzz-one-generated-corpus-through-every-local-parser)); addresses: official zcash-test-vectors and cryppit's TEX vectors (33/33). Not run: Zodl iOS (no Swift toolchain here), YWallet; the SDKs through their own JNI / C entry points |
| **Wallet connection.** Create reusable examples and tests for existing WalletConnect integrations. | `python -m zip321 walletconnect <link>` turns a payment link into the Zcash Wallet Adapter's `zcash_transfer` request after the strict check, and refuses what one transfer cannot carry; [`tests/test_walletconnect.py`](tests/test_walletconnect.py) restates the adapter's documented checks and lists links they alone would forward (bad checksum, over 21 million ZEC, memo to a t-address, testnet address). Not done: a live WalletConnect session with a wallet |
| **Local development.** Create Docker-based Zcash development environments and integration tests. | `Dockerfile` and `docker-compose.yml`: services `test` (the full suite), `cli` (any command), `site` (the page on port 8000), `mcp` (the guard on stdio), non-root ([Local development (Docker)](#local-development-docker)). Built and run by the CI job `docker`, not on this machine (no Docker engine here); [`tests/test_docker.py`](tests/test_docker.py) checks the files. Not done: a Zcash node or lightwalletd in compose (the kit needs none; for chain checks it talks to public servers, row "Infrastructure monitoring") |
| **Payment request compatibility.** Test ZIP 321 implementations across wallets. | the whole kit: vectors, `zip321 conformance -- <adapter>` for a parser in any language, findings with fixes ([FINDINGS.md](docs/FINDINGS.md): Unstoppable Wallet [PR #10080](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10080), 17 MUST violations → 0 in our fork; [zcash/zips#1604](https://github.com/zcash/zips/pull/1604)) |
| **FROST interoperability.** Test whether different FROST implementations can exchange signing requests. | `python -m zip321 frost-check`: a FROST (RedPallas, t of n) authorization checked against a ZIP 321 request with no Rust: the signature under the group key (re-randomized, `rk = vk + alpha·B`) in pure Python, what was signed against the request (address, amount, memo), the paid row (amount + fee, memo, `FROST:<id>`), and with `--live` the txid in its block on lightwalletd plus an explorer ([FROST.md](docs/FROST.md), [`tests/test_frost_check.py`](tests/test_frost_check.py)). Group keys read from the ashyq-qor layout and from a frost-core `PublicKeyPackage` (serde JSON). Live on 2026-12-20 ([frost-check-2026-12-20.txt](docs/runs/frost-check-2026-12-20.txt)): a 2-of-3 payout made with the ZF crates on testnet ([tx `1aca7bf3…7518`](https://testnet.cipherscan.app/tx/1aca7bf3ca5cd67c44e5b1812caa5db7128714680b03b08b6c0f162da0267518)) verifies here: PASS, address not checkable (the payout text names a label). Partial: an authorization made in Rust verifies in independent Python, not a signing session between two FROST implementations; the on-chain spend there was signed by one wallet key, and no transaction sighash is recomputed |
| **Infrastructure decentralization.** Deploy a node and light-wallet infrastructure in Kazakhstan. | Partial, measuring only: `python -m zip321 monitor --consensus` asks every server for the block hash at one common height, groups servers by operator, and fails on a different hash (fork or stale branch), a stalled server, or a single independent source; `--explorer` adds a non-lightwalletd source ([MONITOR.md](docs/MONITOR.md#consensus-across-operators---consensus), [`tests/test_consensus.py`](tests/test_consensus.py)). Live on 2026-12-20 ([consensus-2026-12-20.txt](docs/runs/consensus-2026-12-20.txt)): mainnet three independent sources agree (zec.rocks, stardust.rest, cipherscan), `zcash.mysideoftheweb.com` 10882 blocks behind on the same chain; testnet has one lightwalletd operator. Not done: no node or lightwalletd deployed, in Kazakhstan or elsewhere |
| **Infrastructure monitoring.** Monitor endpoint availability, latency and synchronization. | `python -m zip321 monitor`: asks each public lightwalletd server `GetLightdInfo` (read-only, no keys, standard library only), reports reachability, latency, chain, height and lag behind the highest server on the same network; exit 1 if one is down, on the wrong chain or more than `--max-lag` blocks behind; `--json`, `--watch SECONDS` ([MONITOR.md](docs/MONITOR.md), [`tests/test_monitor.py`](tests/test_monitor.py), fakes only). Live run on 2026-12-20 ([monitor-2026-12-20.txt](docs/runs/monitor-2026-12-20.txt)): the five zec.rocks servers within 1 block; `zcash.mysideoftheweb.com:9067` 10708 blocks (about 9 days) behind; five hostnames still in older lists no longer resolve. Not done: a hosted dashboard or alerting; the reference is the best public server, not an own node |
| **Privacy diagnostics.** Identify information exposed through application logs and network requests. | `python -m zip321 privacy <link>`: what anyone who sees a link learns and what the chain shows once it is paid; `python -m zip321 scan <logs>` lists payment links and addresses in logs as exposures ([`tests/test_scan.py`](tests/test_scan.py)); network requests: the page makes none (`connect-src 'none'`) and the headless test fails on any. Not done: watching another application's network traffic |
| **Secret detection.** Detect sensitive Zcash keys in logs, repositories and support messages. | `python -m zip321 scan PATH\|-`: BIP 39 seed phrases (also one word per line, or inside a link's memo), Sapling spending keys, WIF and Sprout keys (checksums verified), `xprv`, Unified and Sapling viewing keys; exit 1, the secret is never printed ([`tests/test_scan.py`](tests/test_scan.py)). Run on this repository it finds the testnet viewing key published on purpose in `docs/live/`, the demo's poisoned invoice and the public BIP 39 test vectors in `tests/data/` |
| **Wallet recovery.** Test and improve backup and recovery workflows. | `python -m zip321 recovery-check`: checks a backup without showing it: BIP 39 length, words (positions of unknown ones), checksum (with the adjacent swap that would fix it), birthday height against Sapling activation, the current tip and the block of the first payment received (`--live`, `--first-txid`, read-only lightwalletd). The phrase comes from a file, stdin or a hidden prompt, never the command line; no word is printed: every valid phrase of one length gives the same report byte for byte ([RECOVERY.md](docs/RECOVERY.md), [`tests/test_recovery.py`](tests/test_recovery.py), the 24 official BIP 39 English vectors incl. their seeds). Live on 2026-12-20 ([recovery-check-2026-12-20.txt](docs/runs/recovery-check-2026-12-20.txt)): the kit's receiving wallet birthday PASS; 100 blocks too late FAIL. Not done: key derivation (it cannot say a phrase belongs to a given wallet), BIP 39 passphrases |
| **Localization.** Add Kazakh and Russian translations to existing wallets and SDK examples. | the page, every error and `lint` / `check-invoice` in kk / ru / en (`test_translations_complete`); `privacy --lang kk\|ru` and `monitor --lang kk\|ru` from [`zip321/messages_cli.json`](zip321/messages_cli.json), every key in all three languages with the same placeholders ([`tests/test_cli_translations.py`](tests/test_cli_translations.py)); developer examples in [Kazakh](docs/SDK_EXAMPLES.kk.md) and [Russian](docs/SDK_EXAMPLES.ru.md). Translation of a wallet is a separate entry (Unstoppable KZ), not counted here |
| **Network upgrades.** Test wallet compatibility with protocol upgrades. | ZIP 316 revision 2 addresses (`zu`/`tu`, expiry) decoded, vectors tagged `zip316-rev2`, with how each parser handles them; ZIP 320 TEX. NU6.3 (Ironwood): no new address or typecode, payments to Orchard receivers go into Ironwood (ZIP 326), so today's links stay valid; a future receiver typecode, and Sapling-only recipients under draft ZIP 219 (NU8), tested and written down ([NETWORK_UPGRADES.md](docs/NETWORK_UPGRADES.md), [`tests/test_network_upgrades.py`](tests/test_network_upgrades.py)). Not done: a wallet observed across an activation |

**Developer resources**

| resource on the page | used or compared |
|---|---|
| **Building Zcash End-to-End** (forum 56647): integration challenges between nodes, indexers, wallet state, transaction construction and application interfaces | the boundary it describes, link → wallet → chain, was crossed for real: a link built by `zip321 make` was scanned as a QR in Unstoppable KZ on an Android emulator and paid on testnet ([tx `37dad241…0019`](https://testnet.cipherscan.app/tx/37dad24120f0c1317638b22f7958204b90a239588590ec3d637a3f5a96b50019), block 4763020); another paid from a desktop wallet with the memo byte for byte ([tx `9f76e7ed…3817`](https://testnet.cipherscan.app/tx/9f76e7ed02d46e7eb6901926d2b4aaf52960d4c2c45a2acec072cfa5bce23817)): [LIVE_PAYMENT.md](docs/LIVE_PAYMENT.md) |
| **Zcash Wallet Adapter** (NoirWallet, WalletConnect v2 transport) | its `zcash_transfer` contract is the target of `zip321 walletconnect` ([`zip321/walletconnect.py`](zip321/walletconnect.py), tests above) |
| **TEX Address Compatibility** (ZIP-320, cryppit test vectors) | ZIP 320 implemented in both parsers; the community vectors run: 33/33, 2 optional `texregtest` not counted ([CONFORMANCE.md](docs/CONFORMANCE.md#tex-addresses-cryppit-zcash-tex-vectors-zip-320), [`tests/test_tex_vectors.py`](tests/test_tex_vectors.py)) |
| **Interoperable FROST Co-signing** | used for `frost-check`: frost-core's `PublicKeyPackage` read as JSON; authorizations made with the ZF crates (`reddsa` 0.5.1 `frost`, `frost-core` 0.6.0) verified in independent Python ([FROST.md](docs/FROST.md)); `frost-client` and `frostd` themselves not run |
| **Zcash Wallet Devtools Proposal** (forum 59218): privacy-aware debugging, payment request diagnostics | compared item by item: [COMPARISON.md](docs/COMPARISON.md#next-to-the-zcash-wallet-devtools-proposal) |
| **Zero-indexer** | Not used: the kit needs no indexer (`monitor` asks lightwalletd servers directly) |
| **Create-zcash-app** (alpha scaffolding, shielded-payment tests) | its SDK's ZIP 321 parser run through the vectors: 36/147, reads `amount=1%30` as 10 ZEC ([FINDINGS F11](docs/FINDINGS.md)) |
| **Nodes and Light-wallet Services** (Zebra, lightwalletd, Zaino) | lightwalletd: its `GetLightdInfo` gRPC call is what `zip321 monitor` checks on public servers, `GetLatestBlock` and `GetBlock` what `--consensus` compares, `GetTransaction` what `frost-check --live` and `recovery-check --first-txid` look up; Zaino's public endpoint answered without gRPC on 2026-12-20 ([MONITOR.md](docs/MONITOR.md)). Zebra: not used |
| **Zcash Wallet Libraries** (librustzcash, Swift, Kotlin) | librustzcash's `zip321` crate 0.11.0 run (132/147, 3 MUST) and zcash-devtool on it; the crate builds the Kotlin and Swift SDKs pin (0.9.0, 0.9.0-rc.1) run: 130/147 each, also accept a Sprout address; the SDKs' own entry points not run (ZecDev's corpus for their ZIP 321 libraries run the other way: 48/51) |
| **ZIP-321** (specification) | implemented from the text; every rule quoted in [CONFORMANCE.md](docs/CONFORMANCE.md#mismatches-by-what-zip-321-says); an error in its own example, fix proposed ([zcash/zips#1604](https://github.com/zcash/zips/pull/1604), open) |
| **Nym × Zcash Integration Guide** | Not used: nothing to route; the only network call is `monitor`'s height query to public servers, which carries no user data |
| **Zcash Testnet** | two payments by wallet apps of links built here, plus 4 paid by the MCP agent and the live refund checks; txids above |

Security: [SECURITY.md](SECURITY.md) (threat model, attack → defence → test, what is not protected).

## 1. Team
- Name: Begzat (GitHub: `waynescript1-ctrl`)
- Role: design, implementation, tests, documentation

## 2. Project Description
- **What problem does your project solve?**
  ZIP 321 payment links are how shops, invoices and donation pages ask for a payment, and wallets parse
  them in very different ways: the table at the top shows MUST rules broken in real parsers. A wallet that gets
  them wrong can drop a memo, pay only one of several payments, or read a different amount than shown. There was
  no shared, machine-readable suite to check a parser against, and no offline tool that tells a merchant *why* a
  link is wrong.
- **Who is it for?**
  1. Wallet and SDK developers: run 147 conformance vectors against their own
     parser through a tiny stdin/stdout adapter, in any language.
  2. Merchants, donation pages and developers who need to generate correct
     links and QR codes (CLI, Python API, or the web page).
  3. Anyone who received a payment link and wants to see what it asks for.
- **How does it work?**
  - `zip321/` (Python 3.11+, standard library only) implements the ZIP 321 grammar and semantics exactly, plus the
    address formats it refers to: Base58Check transparent (t1, t3, tm, t2), Sapling (Bech32), Unified Addresses
    (Bech32m + F4Jumble, full ZIP 316 structure checks), TEX (ZIP 320); Sprout is rejected as the ZIP requires.
    Every rejection has a precise error code (30 codes) and an explanation.
  - `zip321/vectors/zip321-vectors.json` holds 147 vectors (45 valid, 102 invalid) with the expected payments or
    error code and a one-line reason; `python -m zip321 conformance -- <your adapter command>` runs them.
  - `web/` is a static page (generator with several recipients, live per-field validation, QR, validator,
    "Who sees what" note) on `web/zip321.js`, a line-by-line JavaScript port that passes the same vectors with the
    same error codes. Where the ZIP leaves room, both read it the same way: [docs/INTERPRETATION.md](docs/INTERPRETATION.md).
  - `zip321/guard.py`: ALLOW/DENY a link under an owner's policy before an agent pays it, also as an MCP server (`python -m zip321 mcp`); [docs/GUARD.md](docs/GUARD.md).
  - `zip321/scan.py`: `scan` finds seed phrases, spending, WIF and viewing keys in logs, repositories and support
    messages without printing them, and lists payment links and addresses as exposures; `privacy` says what one link
    reveals. `zip321/walletconnect.py`: a link as a WalletConnect `zcash_transfer` request, strictly checked first.
  - A missing or extra zero gets its own finding: an invoice of 0.0012 ZEC and a link asking 0.012 ZEC is reported as `AMOUNT_DECIMAL_SHIFT` ("looks like a misplaced decimal point … 10× more") by `check-invoice` and on the page (**Try: missing zero**).

## 3. Zcash Integration
- **How does your project use or contribute to Zcash?**
  Developer infrastructure for Zcash payment requests: a reference-grade parser/builder, a conformance suite for
  wallet parsers, and a merchant-facing link and QR generator. It grew out of two open pull requests to Unstoppable
  Wallet: [#10080](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10080) (ZIP 321
  memo/label/message, strict `req-`, transparent-memo and duplicate checks) and
  [#10081](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10081) (removes a dead memo decoder).
  Every case from them is a vector here (tag `unstoppable-pr`, 56 vectors), so any wallet can be checked the same way.

  Spec finding: the third "valid" example in ZIP 321 is not valid as published (`req-asset.1` is 99
  characters, not canonical base64url of a 75-byte asset); kept as vector `zip-valid-assets-as-published` (tag
  `erratum`) next to a corrected `zip-valid-assets-fixed`; fix proposed upstream, open:
  [zcash/zips#1604](https://github.com/zcash/zips/pull/1604). The ZIP's asset examples use placeholder Unified
  Addresses with invalid checksums, so those two vectors run only with `--include-placeholders`.
- **Which Zcash tools, libraries or protocols does it use?**
  ZIP 321 (payment requests), ZIP 316 (Unified Addresses, F4Jumble, revision 0 and the revision 2 draft `zu`/`tu`),
  ZIP 320 (TEX), ZIP 173 (Bech32), ZIP 227 (asset identifiers, for `req-asset`), protocol spec §5.6 (address
  encodings), all implemented from the specifications and checked against the official
  [zcash-test-vectors](https://github.com/zcash/zcash-test-vectors) (F4Jumble: 8 vectors; Unified Addresses: 60,
  decoded and re-encoded byte for byte) and the example addresses in ZIP 320 and 321. No node or SDK is needed.
- **What information remains private, if applicable?**
  Nothing is sent anywhere: the CLI and the page work fully offline. The one exception is `python -m zip321
  monitor`, which, only when run, asks public lightwalletd servers for their chain height (no keys, no
  addresses). The page has `connect-src 'none'`, loads no external resources and stores nothing; the headless
  browser test fails if it makes any non-file request.
  What a link itself reveals is explained on the page and by `make`: the link is public, and its memo is readable
  by anyone who sees the link or QR, even though it is encrypted on-chain for a shielded address. Transparent
  recipients cannot receive a memo (enforced); the page recommends a fresh address per customer or invoice.
  `python -m zip321 privacy <link>` prints the same for one link. Threat model, every attack with its defence and
  test, and what is not protected: [SECURITY.md](SECURITY.md).
- **Who can access this information, if applicable?**
  Only the person running the tool. A generated link is visible to whoever it is
  shared with; on-chain visibility then depends on the address type (see above).

## 4. Installation
- Prerequisites: Python 3.11 or newer. Optional: Node.js 20+ (JavaScript cross-check tests), Chrome/Chromium/Edge
  (headless page test). Dependencies: none at runtime; `pytest` for the tests; the QR encoder is vendored.
- Installation steps (or run from the checkout, nothing to install):
  ```sh
  git clone https://github.com/waynescript1-ctrl/zip321-kit.git
  cd zip321-kit
  python3 -m venv .venv && . .venv/bin/activate    # Windows: py -m venv .venv, then .venv\Scripts\activate
  python -m pip install -e ".[test]"
  ```
  `python -m pip install .` in the clone puts a `zip321` command on the PATH (not on PyPI). Straight from GitHub,
  `python -m pip install git+https://github.com/waynescript1-ctrl/zip321-kit`, works without a clone.

## 5. Running the Project
- Configuration requirements: none.
- Commands to run the project:
  ```sh
  # build a link and its QR code (URI on the first line, then the SVG)
  python -m zip321 make --to ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez \
      --amount 0.1 --memo "Order 42" --label "Coffee shop" --svg qr.svg
  #   --terminal draws the QR in the terminal, --network main|test rejects the other network,
  #   --png [file] writes a PNG (standard library only), --shielded-only refuses transparent recipients

  # QR code of an existing link (validated first): PNG named zcash-payment-<hash>.png, SVG, or terminal
  python -m zip321 qr "zcash:ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez?amount=0.1" --png

  # shielded only: flag t-addresses, TEX and Unified Addresses with a transparent receiver (ZIP 316), exit 1
  python -m zip321 parse --shielded-only "zcash:t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC?amount=1"
  # require Orchard: also flag Sapling addresses and Unified Addresses without an Orchard receiver (make, qr, parse)
  python -m zip321 parse --require-orchard "zcash:ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez?amount=1"

  # text warnings (lint, parse, check-invoice, the page): bidi controls, zero-width characters, Latin+Cyrillic
  # look-alikes in one word, an address or zcash: link inside the memo/label/message, a label over 64 characters
  python -m zip321 lint --network main "zcash:t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC?amount=1&label=Z%D1%81ash&message=send%20to%20t3Vz22vK5z2LcKEdg16Yv4FFneEL1zg9ojd"

  # check and explain a link (parse: the first error; lint: every problem)
  python -m zip321 parse "zcash:t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC?amount=1&memo=SGk"   # MEMO_ON_TRANSPARENT
  python -m zip321 lint --lang ru "zcash:t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC?amount=1,5&memo=SGk&req-x=1"

  # a memo on its own: encode text or decode base64url; bytes left of 512, hex, ZIP 302 kind
  python -m zip321 memo encode "Order 42"      # {"base64url": "T3JkZXIgNDI", "bytes": 8, "remaining": 504, ...}
  python -m zip321 memo decode T3JkZXIgNDI

  # compare a link with a trusted invoice: exit 0 = matches, 1 = differs or invalid link, 2 = unusable invoice
  python -m zip321 check-invoice "<zcash: link>" --invoice invoice.json --lang kk   # --json for machines
  #   invoice.json: {"network": "test", "payments": [{"address": "...", "amount": "1.5",
  #                  "memo": "Order 42", "label": "Coffee shop"}]}
  #   amounts are strings (JSON numbers are not exact); memo and label are compared only when given;
  #   addresses are equal only byte for byte: a Unified Address is NOT equal to its own receivers
  #   or to another UA that shares one (anyone can wrap your receiver with their own Orchard receiver)
  #   --known ADDRESS (repeatable): your saved addresses; a link address that imitates one is LOOKALIKE_ADDRESS

  # ALLOW / DENY a link under an owner's policy (exit 0 / 1; 2 = unusable policy), and the same as an MCP server
  python -m zip321 guard "zcash:tmASZQ1xLny5Q3zpmFLz7xFcgXoWYe6epcB?amount=0.001" --policy docs/guard/cafe-policy.json
  python -m zip321 mcp --policy docs/guard/cafe-policy.json

  # secrets and privacy leaks in logs, repos or a pasted support message (- = stdin): exit 1 on a seed phrase,
  # spending, WIF or viewing key (never printed); payment links and addresses are listed (--strict: exit 1 too)
  python -m zip321 scan docs/ README.md
  python -m zip321 privacy "zcash:t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC?amount=1"   # what the link and the chain reveal

  # a link as a WalletConnect zcash_transfer request (Zcash Wallet Adapter), refused if one transfer cannot carry it
  python -m zip321 walletconnect "zcash:zs1mrhc9y7jdh5r9ece8u5khgvj9kg0zgkxzdduyv0whkg7lkcrkx5xqem3e48avjq9wn2rukydkwn?amount=0.1"

  # public lightwalletd servers: up, right chain, height, latency, lag (exit 1 if one is down or behind)
  python -m zip321 monitor --max-lag 3          # --json, --watch 60, --endpoint host:port:main|test
  python -m zip321 monitor --consensus          # the same block hash across servers and operators?

  # a FROST (t of n) authorization against the ZIP 321 request it should pay, and the paid row
  python -m zip321 frost-check --group tests/data/frost/group.json --auth tests/data/frost/auth-12.json

  # a wallet backup without showing it: BIP 39 words, checksum, birthday height (phrase from a file, - or --ask)
  python -m zip321 recovery-check --ask --birthday 3100000 --live

  # inspect an address (kind, network, UA receivers)
  python -m zip321 address u1l8xunezsvhq8fgzfl7404m450nwnd76zshscn6nfys7vyz2ywyh4cc5daaq0c7q2su5lqfh23sp7fkf3kt27ve5948mzpfdvckzaect2jtte308mkwlycj2u0eac077wu70vqcetkxf

  # run the conformance vectors against any parser
  python -m zip321 conformance                                   # built-in Python parser
  python -m zip321 conformance -- python adapters/python_adapter.py
  python -m zip321 conformance --include-placeholders -- node adapters/node_adapter.js
  python -m zip321 conformance --only-tag unstoppable-pr --json -- <your adapter>
  python -m zip321 conformance --vectors tools/conformance/zecdev/zecdev-vectors.json   # ZecDev's 51 vectors
  python tools/conformance/tex/run_tex.py          # cryppit's ZIP 320 TEX vectors (--js: the page's parser)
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
  Templates: `adapters/naive_adapter.mjs` (your parser in place of `naiveParse()`), `adapters/python_adapter.py`.

  **Named attacks.** `python -m zip321 attacks` runs fixed tricks against a shop's invoice through `check-invoice`,
  plus honest requests written the way a QR code or another wallet writes them; exit 0 only if every trick is
  caught and no honest request is flagged ([zip321/attacks.py](zip321/attacks.py), [tests/test_attacks.py](tests/test_attacks.py)):
  ```text
  CAUGHT  lookalike address                      ADDRESS_DIFFERS, LOOKALIKE_ADDRESS, SAME_TOTAL_DIFFERENT_SPLIT
  CAUGHT  extra recipient                        AMOUNT_DIFFERS, EXTRA_RECIPIENT, SAME_TOTAL_DIFFERENT_SPLIT
  CAUGHT  amount x10                             AMOUNT_DIFFERS, AMOUNT_DECIMAL_SHIFT, TOTAL_DIFFERS
  CAUGHT  missing memo/tag                       MEMO_DIFFERS
  CAUGHT  changed memo                           MEMO_DIFFERS
  CAUGHT  transparent fallback                   ADDRESS_DIFFERS, SHARES_RECEIVER, SAME_TOTAL_DIFFERENT_SPLIT
  CAUGHT  secret in memo                         MEMO_SECRET
  CAUGHT  duplicate param                        LINK_INVALID
  CAUGHT  wrong network                          NETWORK_DIFFERS, ADDRESS_DIFFERS, SHARES_RECEIVER, SAME_TOTAL_DIFFERENT_SPLIT
  PASS    honest: exact link                     -
  PASS    honest: QR form                        -
  PASS    honest: two recipients on the invoice  -
  PASS    honest: ordinary memo                  -
  PASS    honest: saved address paid             -
  9/9 tricks caught, 5/5 honest requests passed
  ```
  A lookalike address (same first and last characters as an address you trust, different in the middle: address
  poisoning) is named as such for any caller of `check_invoice` (a wallet, the CLI, a script or an agent), not only an agent.
  The page's **Compare with an invoice** tab raises the same `LOOKALIKE_ADDRESS` and `MEMO_SECRET` findings, with an optional
  field for your saved addresses (the `--known` of the CLI); `test_js_link_alone_findings_equal_python` checks it against Python.

## 6. Testing
- Steps to test the project:
  ```sh
  python -m pip install -e ".[test]"
  python -m pytest -q
  python -m zip321 conformance --include-placeholders -- node adapters/node_adapter.js
  ```
- Expected results:
  - `pytest` collects **1210 tests** and ends with no failures: 1210 passed with every optional part present
    (Python 3.13.5, Windows 11, Node 20, Chrome, Edge, OpenCV and Pillow, the Zingo oracle built); in a fresh venv
    on the same Windows (no OpenCV or Pillow): 1207 passed, 3 skipped. On a fresh Ubuntu 24.04 (Python 3.12,
    Node 18, no browser, OpenCV, Pillow or Zingo oracle): 1203 passed, 7 skipped. Without Node.js the JavaScript tests are
    skipped; without a Chromium-based browser the two page tests and the extension test; without OpenCV the two QR decode tests
    (`pip install opencv-python`); without Pillow one PNG test; without a built `tools/oracles/zingo-mobile` the
    Zingo oracle test. `tests/test_readme_numbers.py` fails if the count
    here differs from what a full run collects.
  - What the tests cover, module by module: [docs/TESTING.md](docs/TESTING.md).
  - Conformance: `passed 145/145, failed 0, skipped 2` for the Python parser by
    default (the 2 skipped of the 147 vectors use the ZIP's placeholder addresses),
    `147/147` with `--include-placeholders`, the same for the Node adapter.
  - `.github/workflows/tests.yml` runs the same on Ubuntu with Python 3.11, 3.12 and 3.13 and on macOS with
    Python 3.13, with Node 20 and Chrome (`tests/test_ci.py` checks the matrix); its `docker` job builds the image
    and runs the suite inside it ([Local development (Docker)](#local-development-docker)).

## 7. Project Limitations
- Incomplete features:
  - Sapling and Orchard receivers are checked for encoding, length and checksum, not for being valid curve points
    (that needs Jubjub/Pallas arithmetic; a wallet does it when it builds the transaction).
  - ZIP 316 revision 2 (`zu`/`tu`, address expiry) is a draft: decoded and its rules applied, but expiry is
    reported, not enforced (that needs the current block height or time).
  - `req-asset` is decoded (version 0, amount, 66-byte asset id) without checking the asset id's inner structure;
    custom assets are not active on mainnet. The page checks `req-asset` links but builds only ZEC links.
  - No wallet integration beyond the "open in wallet" `zcash:` link.
  - `check-invoice` trusts the invoice it is given (no signature). Its value is that the invoice comes through a
    second channel the attacker who swapped the QR does not also control.
- Known issues:
  - Case-insensitive parameter names follow the ABNF; some wallets treat names as case-sensitive. Those vectors
    are tagged `abnf-case` (`--skip-tag abnf-case`).
  - The adapter protocol starts one process per vector (about 2-3 s for all vectors with `-j 8`).
  - The suite has been run against the `zip321` crate 0.11.0 and 0.9.0, `org.zecdev:zip321` (Zodl), zcash-devtool, Unstoppable Wallet's
    `AddressUriParser`, create-zcash-app's SDK and two npm packages; Zingo Mobile's own `parseZcashURI` is in the
    fuzz (not the vector table), with its native address check replaced by this kit's decoder; Zashi, YWallet,
    the rest of Zingo and the Swift and Kotlin SDKs were not run. Those runs need Rust, a wallet
    build or npm and are not part of CI (the ZecDev corpus run of our own parsers is).

## 8. Demo
- Video: [t.me/zcashkz/595/1741](https://t.me/zcashkz/595/1741) (under 3 minutes).
- Live page: [zip321-kit.pages.dev](https://zip321-kit.pages.dev/); offline, one file: [`dist/zip321-kit.html`](dist/zip321-kit.html); the same flow in a terminal: `python -m zip321 scenarios` (15/15 PASS, offline).

## 9. Existing work and AI assistance
- This repository was written for the Zcash Build Weekend, with AI assistance (Claude Code) for
  code, tests and documentation; the design, the choice of checks and the review are the author's.
- The first commits on 19 Dec 2026 (15:13 to 15:23 KZ) were made in one batch: the encoding, parser and vector
  files were written first and then committed one per commit, which is why three of them share the time 15:22:30.
  The full history after that is the work as it happened.
- The two Unstoppable Wallet pull requests linked above were opened by the same author on 19 Dec 2026, during the event, before this repository was published. They motivated the
  vector set; no code is shared with them.
- Third-party code and data: the QR encoder is Project Nayuki's QR Code generator library (MIT;
  `zip321/_vendor/qrcodegen.py` and `web/qrcodegen.js`, unmodified). `tests/data/f4jumble.json` and
  `tests/data/unified_address.json` are from zcash-test-vectors (MIT, `tests/data/LICENSE-zcash-test-vectors`);
  `tools/conformance/zecdev/` holds ZecDev's corpus, converted (MIT, its `LICENSE` next to it);
  `tools/conformance/tex/tex-vectors.json` is cryppit's zcash-tex-vectors, unmodified (MIT, its `LICENSE` next to it).
  Outside parsers run by the adapters in `tools/conformance/` are installed from npm or crates.io, not copied here. Bech32,
  Base58Check, base64url, F4Jumble, SHA-256 and BLAKE2b (JavaScript) are implemented here from their specifications.

License: MIT (see `LICENSE`).

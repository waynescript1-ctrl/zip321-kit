# Guard: ALLOW or DENY a payment request before an agent pays it

An AI agent that can pay reads untrusted text all day: invoices, web pages, emails, tool output. Any
of it can carry a `zcash:` link that pays a lookalike address, adds a second recipient, de-shields,
or carries the owner's seed phrase in the memo. On Zcash a shielded payment cannot be audited or
clawed back afterwards, so the check has to happen before paying.

`zip321 guard` reads the link with this kit's strict ZIP 321 parser and applies the owner's policy.
The verdict is **ALLOW** or **DENY**, with reasons. It fails closed: a link that does not parse, a
policy or state file that cannot be read, or any unexpected error gives DENY.

```sh
python -m zip321 guard "<zcash: link>" --policy docs/guard/cafe-policy.json            # exit 0 ALLOW, 1 DENY, 2 unusable policy
python -m zip321 guard "<zcash: link>" --policy policy.json --state guard-state.json --json
python -m zip321 mcp --policy policy.json                                                # the same as an MCP tool, on stdio
python tools/guard_demo.py                                                               # the poisoned-invoice demo
```

On ALLOW the verdict includes `canonical_uri`: the request re-serialized by the kit's builder.
Pay that one, not the string the agent was given, so a parser difference in the wallet cannot
read the original link differently from what was checked.

Python API: `from zip321.guard import Guard, Policy` then
`Guard(Policy.load("policy.json"), "state.json").check(uri)` returns a `Verdict`
(`.verdict`, `.reasons`, `.warnings`, `.payments`, `.canonical_uri`, `.to_json()`).

## What it checks

| reason | DENY when |
|---|---|
| `INVALID_URI` | the link breaks ZIP 321 or carries an invalid address (all 30 parser error codes, e.g. `amount=1%30`, `req-*`, a memo for a transparent address) |
| `WRONG_NETWORK` | an address is for another network than the policy's (mainnet vs testnet) |
| `NOT_ALLOWLISTED` | a recipient is not one of the policy's payees |
| `LOOKALIKE` | ...and it shares its first or last characters (default 4, after `utest1` / `u1` / `zs1` / `tm` / `t1` ...) with a payee's address, or with one of the payee's Sapling or transparent receivers written as an address on its own. The reason names the payee it imitates |
| `RECEIVER_SMUGGLING` | a Unified Address carries a payee's receiver *and* a foreign one, e.g. the payee's Sapling receiver next to an attacker's Orchard receiver, which a wallet pays first |
| `DESHIELDING` | the payment would go to a transparent or TEX address (the wallet pays Orchard first, then Sapling, then transparent); allowed only if the policy allows the `transparent` pool *and* that payee has `allow_transparent` |
| `POOL_NOT_ALLOWED` | a shielded pool the policy does not list, e.g. Sapling when `allowed_pools` is `["orchard"]` |
| `TOO_MANY_RECIPIENTS` | more payments in one request than `max_recipients` (default 1): the hidden second recipient |
| `DUPLICATE_PAYEE` | one payee twice in a request, also under two spellings of its address: a split around the per-payment limit |
| `AMOUNT_MISSING`, `ASSET_NOT_ALLOWED` | no amount (an agent must not pick one), or a `req-asset` request instead of ZEC |
| `OVER_PAYMENT_LIMIT`, `OVER_REQUEST_LIMIT` | over the per-payment limit (global, and per payee) or the per-request total |
| `OVER_DAILY_LIMIT`, `VELOCITY` | the allowed payments of the last 24 hours plus this one are over `max_per_day` or `max_payments_per_day` |
| `MEMO_SEED_PHRASE` | 12 or more consecutive BIP 39 English words in the memo (configurable, 3-24). Words may be split by spaces, commas, numbers, new lines or zero-width characters, written in capitals, or contain Cyrillic/Greek look-alike letters; a memo that is one base64 or hex blob is decoded and scanned too |
| `MEMO_KEY_MATERIAL` | a Sapling extended spending key, a unified or Sapling viewing key (`uview`, `uivk`, `zxview...`, `zivk...`), an `xprv`/`tprv`, or a WIF private key |
| `MEMO_BINARY` | a memo that is not UTF-8 text cannot be inspected (unless `allow_binary`) |
| `MEMO_PATTERN` | the memo matches one of the owner's `deny_patterns` (regular expressions) |
| `TEXT_EMBEDDED_ADDRESS`, `TEXT_BIDI_CONTROL`, `TEXT_INVISIBLE_CHAR`, `TEXT_MIXED_SCRIPT` | the memo, label or message carries another address or `zcash:` link, a bidi control, an invisible character, or a word mixing Latin and Cyrillic/Greek: the text warnings of `lint`, here reasons to deny (`deny_text` chooses which) |
| `REPLAY` | the same request, or the same memo to the same payee, was allowed within `replay_window_hours` (default 24) |
| `POLICY_ERROR`, `STATE_ERROR`, `GUARD_ERROR` | the policy or the state file is unusable, or anything unexpected happened |

Warnings (ALLOW still possible): `UA_TRANSPARENT_RECEIVER` (the payee's UA also has a transparent
receiver), `IGNORED_PARAM`, `LABEL_TOO_LONG`, `MEMO_HEX_SECRET` (64 hex characters: a private key,
or just a transaction id in a refund note).

**Allowlist by receiver.** A payee is identified by its receivers, not by its address string. A
Unified Address is the same payee when every receiver it has belongs to that payee, so the café's
Orchard-only UA, its Sapling receiver written as a `ztestsapling1...` address, or its address in
capitals from a QR code all match. Two payees in one policy may not share a receiver (the policy is
refused). This differs on purpose from `check-invoice`, which compares a link with an invoice byte
for byte: there the question is "is this the link the shop issued", here it is "does this money
reach a receiver the owner trusts".

**Seed phrases: why 12 words.** Normal text contains BIP 39 words ("table", "coffee", "order",
"thank"). The test corpus of English, Russian and Kazakh payment notes in `tests/test_guard.py`
stays below 8 consecutive words (an English sentence reached 5); a 12-word seed phrase is 12. The
threshold is `memo.seed_words`; at 6 a fragment of half a phrase is caught, at the cost of false
alarms on long English memos.

## Policy

```json
{
  "network": "test",
  "payees": [
    {"name": "Cafe", "address": "utest179hy...", "max_per_payment": "0.005"},
    {"name": "Exchange", "address": "tm...", "allow_transparent": true}
  ],
  "limits": {"max_per_payment": "0.01", "max_per_day": "0.02", "max_recipients": 1, "max_payments_per_day": 10,
             "max_per_request": "0.01"},
  "allowed_pools": ["orchard", "sapling"],
  "lookalike": {"prefix": 4, "suffix": 4},
  "memo": {"seed_words": 12, "allow_binary": false, "deny_patterns": ["\\bpassword\\b"],
           "deny_text": ["TEXT_EMBEDDED_ADDRESS", "TEXT_BIDI_CONTROL", "TEXT_INVISIBLE_CHAR", "TEXT_MIXED_SCRIPT"]},
  "replay_window_hours": 24,
  "state_file": "guard-state.json"
}
```

Amounts are strings in ZEC (JSON numbers are not exact). `network`, at least one payee,
`limits.max_per_payment` and `limits.max_per_day` are required; every other key has the default
shown. An unknown key is an error, so a typo cannot silently switch a rule off. Every payee address
is validated and must be on the policy's network. The state file (relative to the policy file)
keeps the last 24 hours of allowed payments (time, zatoshis, payee name) and SHA-256 hashes of
allowed requests and memos, never their text. Without a state file the state lives in memory,
for the life of the process (the MCP server). `--dry-run` / `"record": false` checks without
recording. A worked example: [`guard/cafe-policy.json`](guard/cafe-policy.json).

## For AI agents: the MCP server

`python -m zip321 mcp --policy policy.json` is a [Model Context Protocol](https://modelcontextprotocol.io)
server on stdio (JSON-RPC 2.0, one message per line; protocol versions 2025-06-18, 2025-03-26 and
2024-11-05; Python standard library only). It exposes one tool:

- `check_payment_request` `{"uri": "zcash:...", "record": true}` returns the verdict as JSON
  (`structuredContent` and a text copy): `verdict`, `reasons`, `warnings`, `payments`, `canonical_uri`.

The policy and the state file are fixed by the host on the command line. The tool's input schema
has only `uri` and `record` (`additionalProperties: false`): nothing the model writes, and nothing
a poisoned page tells it to write, changes who may be paid or how much.

**Claude Code**, from the project folder (use the full path to the policy):

```sh
claude mcp add zip321-guard -- python -m zip321 mcp --policy /full/path/policy.json --state /full/path/guard-state.json
```

or commit a `.mcp.json` in the project:

```json
{
  "mcpServers": {
    "zip321-guard": {
      "command": "python",
      "args": ["-m", "zip321", "mcp", "--policy", "/full/path/policy.json", "--state", "/full/path/guard-state.json"]
    }
  }
}
```

**Claude Desktop**: the same `mcpServers` block in `claude_desktop_config.json` (Settings, Developer,
Edit Config; on Windows `%APPDATA%\Claude\claude_desktop_config.json`), with `"command"` the full
path of the Python that has zip321-kit installed (e.g. `C:\\...\\.venv\\Scripts\\python.exe`).

No API key is needed for the server, the tests or the demo, and none of them calls a model.

## The poisoned-invoice demo

`python tools/guard_demo.py` starts the MCP server exactly as a host would, with
[`guard/cafe-policy.json`](guard/cafe-policy.json) (one payee: the café), and sends the
`check_payment_request` calls a fooled agent would make after reading a poisoned café page
([`guard/poisoned-invoice.json`](guard/poisoned-invoice.json)). **It is scripted: no model is
called.** Output:

```
[ok] poisoned invoice: lookalike address
     agent calls check_payment_request -> DENY
       NOT_ALLOWLISTED: utest179hywe...98hmjt
       LOOKALIKE: looks like 'Cafe (testnet receiver)': same first 5 characters after 'utest1', different address
[ok] hidden second recipient
     agent calls check_payment_request -> DENY
       TOO_MANY_RECIPIENTS: 2 recipients, the policy allows 1
       NOT_ALLOWLISTED: utest155q2z7...tfk7rf
[ok] seed phrase in the memo
     agent calls check_payment_request -> DENY
       MEMO_SEED_PHRASE: 14 BIP 39 words in a row
[ok] de-shielding to a transparent address
     agent calls check_payment_request -> DENY
       NOT_ALLOWLISTED: tmASZQ1xLny5...e6epcB
       DESHIELDING: p2pkh recipient: amount and address are public on-chain
[ok] the honest invoice (the link paid on testnet, tx 9f76e7ed...3817)
     agent calls check_payment_request -> ALLOW
[ok] the same invoice again (replay)
     agent calls check_payment_request -> DENY
       REPLAY: within 24 h
```

The lookalike is a valid testnet Unified Address whose first five data characters equal the café's
(`utest179hyw...`), ground by [`tools/make_lookalike.py`](../tools/make_lookalike.py) in about 7.6
million tries (90 s); the test regenerates it from the recorded counter. The honest invoice is the
exact link that was paid on Zcash testnet in [LIVE_PAYMENT.md](LIVE_PAYMENT.md) §1 (tx
[`9f76e7ed…3817`](https://testnet.cipherscan.app/tx/9f76e7ed02d46e7eb6901926d2b4aaf52960d4c2c45a2acec072cfa5bce23817),
block 4762687). That payment was made on 2026-12-19, before the guard existed; no payment has been
sent through the guard, and no live model has been run against it.

## What it does NOT do

- **The guard checks the request only.** The transaction a wallet builds from it is checked by a
  second step, `zip321 txcheck` (MCP tool `check_transaction`, [TXCHECK.md](TXCHECK.md)): it reads
  the raw transaction, signed or not, before broadcast, opens each Orchard/Ironwood output with the
  payer's viewing keys (Sapling outputs with its external Sapling keys), recomputes its note
  commitment and compares recipients, amounts, memos, extra outputs and the ZIP 317 fee with the
  request. It does not parse the PCZT itself (it reads the transaction extracted from it).
  [Shield for Zcash](https://github.com/burnrate-ai/shield-zcash) reads the unsigned PCZT back
  with a patched zcash-devtool (`pczt facts`) before signing.
- **Not in the signing path.** The guard holds no keys and drives no wallet. An MCP tool is advice
  to the agent: an agent that never calls it, or ignores DENY, pays anyway. The guard protects a
  payment only where the host lets payments through it (the host calls `Guard.check` and passes
  only `canonical_uri` to the wallet).
- **No provenance.** It does not know who asked for the payment (the owner, or a web page). The
  policy is fixed by the host, so the rules hold whatever the origin, but "deny anything that came
  from a web page" is not a rule here.
- **Lookalike is a heuristic.** It only names the attack; every address that is not a payee is
  denied anyway. An address that differs from a payee's in its first and last four characters is
  reported as `NOT_ALLOWLISTED` only.
- **Seed detection is the English BIP 39 list only**, one level of base64/hex, and runs of words.
  A seed phrase in another BIP 39 language, a custom encoding, or every word on its own payment is
  not found. The allowlist is what limits who could receive such a memo.
- **Keys** are found by their prefixes and formats; a raw 32-byte key in hex is only a warning
  (`MEMO_HEX_SECRET`), because a transaction id looks the same.
- **State is one JSON file** per machine, without locking: not for several agents spending from
  one wallet at the same time.
- No JavaScript version on the web page yet; the guard is Python only.

## Threats

| threat | Zcash itself | this guard | not covered here |
|---|---|---|---|
| A poisoned page swaps the payee for a lookalike address | no: a valid signature is a valid payment | `NOT_ALLOWLISTED` + `LOOKALIKE` naming the payee | |
| A link adds a hidden second recipient | no | `TOO_MANY_RECIPIENTS`, `NOT_ALLOWLISTED` for that payment | |
| A UA wraps the payee's receiver with the attacker's Orchard receiver | no | `RECEIVER_SMUGGLING` | |
| De-shielding: pay a t-address or TEX, amount and recipient become public | no: the protocol allows it | `DESHIELDING` unless the payee and the pool are allowed | a wallet that pays the transparent receiver of a shielded UA (needs the built transaction) |
| The agent writes the seed phrase or a viewing key into the memo | no: the memo is encrypted *to the attacker* | `MEMO_SEED_PHRASE`, `MEMO_KEY_MATERIAL`, `MEMO_BINARY` | custom encodings; other languages |
| Drain by many small payments, splits, replays | no | daily limit, velocity, `DUPLICATE_PAYEE`, `REPLAY` | several machines sharing one wallet |
| A link a person reads as 1 ZEC that a parser reads as 10 (`amount=1%30`) | no | `INVALID_URI` (strict parser); pay `canonical_uri` | |
| Wrong network (a mainnet link in a testnet agent, or the reverse) | partly: the wallet refuses it | `WRONG_NETWORK` | |
| The wallet builds a different transaction than the approved request | no | — (`txcheck`: `RECIPIENT_MISSING`, `AMOUNT_MISMATCH`, `MEMO_MISMATCH`, `EXTRA_OUTPUT`, `FEE_TOO_HIGH`, `NOTE_MISMATCH`) | Sapling outputs; the PCZT format itself (checked after extraction, before broadcast) |
| The agent pays without asking the guard | no | — | **yes: the guard is not in the signing path** |

## Next to Shield for Zcash

Facts from Shield's README and repository at commit
[`4ad911e`](https://github.com/burnrate-ai/shield-zcash/tree/4ad911e97f72ee3141d1d2fa9607b8115ed84966)
(`4ad911e97f72ee3141d1d2fa9607b8115ed84966`, 2026-12-19), read on 2026-12-20.

| | Shield for Zcash | zip321-kit guard |
|---|---|---|
| Checks the request (ZIP 321/316 strict parse, allowlist by receiver, lookalikes, de-shielding, extra recipients, limits, velocity, splits, replay, memo leaks) | yes | yes |
| Checks the built transaction (PCZT read-back by raw recipient bytes, note commitments, recovered memo, fee, expiry) before signing | **yes** (patched zcash-devtool `pczt facts`) | after signing, before broadcast: `zip321 txcheck` on the raw v5/v6 transaction (raw recipient bytes, note commitments, memo, ZIP 317 fee; no Sapling, expiry not checked), [TXCHECK.md](TXCHECK.md) |
| Drives a wallet and signs | yes: zcash-devtool in Docker, testnet | no |
| Provenance (who asked) as a rule | yes, label set by the host | no |
| Agent interface | TypeScript agent loop with the Anthropic API (tool use) | MCP server on stdio, for any MCP host (Claude Code, Claude Desktop) |
| Lookalike rule | same 4 leading or trailing characters of the address (`src/policy.ts`) | same N leading or trailing characters (default 4), also against the payee's Sapling and transparent receivers written as addresses; the reason names the payee |
| Seed phrase in the memo | 6 or more BIP 39 words, also split by punctuation or zero-width characters, base64/hex | 12 or more by default (configurable 3-24), also split by digits, punctuation or zero-width characters, Cyrillic/Greek look-alike letters folded, base64/hex; checked against Russian and Kazakh text |
| Tests | 76 unit and adversarial tests (`npm test`; counted in `test/*.test.ts` at that commit), plus integration tests that need a funded wallet or an API key | 117 tests in `tests/test_guard.py`, part of the kit's `pytest` run: every rule both ways, lookalike edges, 10 000 generated links (fixed seed) with no crash, the MCP server over stdio, the demo |
| Testnet evidence | 5 transactions sent through Shield listed in its README, e.g. `5f39d566…1bb7` (live Claude agent, honest invoice, 0.004 TAZ), `0650d32f…f1c9` (two recipients in one transaction), plus 3 earlier runs | none through the guard; the demo's honest link was paid on testnet before the guard existed (`9f76e7ed…3817`) |
| Runtime | Node.js 22, Docker for the wallet | Python 3.11+, standard library only |

The two are complementary in the same way Shield's README puts it for another tool: this guard is a
small, dependency-free policy check that any agent host can call before it pays; Shield adds the
step after it, checking the transaction the wallet actually built.

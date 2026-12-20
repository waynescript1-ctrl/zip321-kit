# Fuzzing

Two kinds of fuzzing were run on 2026-12-19: property-based tests of our own
parser and builder (hypothesis), and differential runs of mutated links through
our parser and the other parsers from [CONFORMANCE.md](CONFORMANCE.md).

## Properties (`tests/test_fuzz.py`)

| property | what is generated |
|---|---|
| build → parse round trip: every field comes back unchanged | 1-4 payments on one network, real addresses of every kind from the vectors, any amount 0..21 000 000 ZEC, any memo bytes (0-512, shielded only), any Unicode label/message, `req-asset` for Orchard UAs, unknown parameters with and without values |
| canonical output: `build(parse(build(x))) == build(x)` | same |
| `parse` never raises anything but `Zip321Error` | any text, and `zcash:` + any text |
| same, plus: an accepted link has one canonical form | links assembled from ZIP 321 pieces (`?`, `&`, `=`, `.`, `%`, names, indices, amounts, memos, addresses, `ZCASH:`, `zcash://`, ...) |
| mutated vectors: no crash; an accepted mutant has a canonical form; `lint` agrees with `parse` (same verdict, same first error) | 1-3 random insertions, deletions or replacements in any of the 147 vector URIs |
| every accepted vector has exactly one canonical form | the valid vectors |
| Python and `web/zip321.js` agree: same verdict, same error code, same offending parameter, same payments | 1 500 mutated vector URIs, sent to Node in one batch |
| Python and `web/zip321.js` agree on verdicts, payments, text warnings and both privacy guards | 10 000 links, seed 321 (next section) |

In CI each property runs 150 examples (about 5 s in total). For a long run:

```sh
ZIP321_FUZZ_EXAMPLES=20000 python -m pytest -q tests/test_fuzz.py --hypothesis-show-statistics
```

## Findings

Both found by the properties above and fixed in this repository, each with a
regression test in `tests/test_uri.py`:

1. **The builder could not take back what the parser returned.** `parse()`
   keeps an unknown parameter of payment N under its name as written
   (`foo.2`), but `build()` rejected names containing a dot. So
   `build(parse(uri))` failed for any multi-payment link with an unknown
   parameter on a payment other than the first. `build()` now accepts the
   indexed name and renumbers it, as it does for every other field.
2. **Python and JavaScript disagreed on the parameter of one error.** For an
   empty parameter name (`...&=x`) both said `INVALID_PARAM_NAME`, but Python
   reported the parameter as `''` and JavaScript as `null`. Python now reports
   `None`. Found only once the differential run was raised to 3 000 mutated
   links.

Generator mistakes the properties showed (not library bugs): unknown names
that differ only in case (`Q`, `q`) are the same parameter under the
case-insensitive reading, and `build()` correctly rejects them as a duplicate.

Long run after the fixes (`ZIP321_FUZZ_EXAMPLES=20000`, Python 3.13.5, Windows 11):
all 7 properties pass; 20 000 examples each for the five generated properties
(the valid-vector property ran out of distinct inputs earlier) and 20 000 mutated
links through Python and JavaScript, in 7 minutes. No further findings.

## Python against JavaScript, 10 000 links (`tools/fuzz_js_python.py`)

The page runs `web/zip321.js`, the command line runs the Python package; a
payer must get the same answer from both. This run sends 10 000 mutated links
through each and compares everything they return: verdict, error code,
offending parameter, payments, text safety warnings (memo, label, message),
`--shielded-only` and `--require-orchard` issues. 65 % of the links are 1-3
random edits of the vector URIs; 35 % take a valid vector and add a label,
message or memo with percent-encoded text: bidi controls, zero-width
characters, a Cyrillic "с", a byte order mark, an address, invalid UTF-8.

```sh
python tools/fuzz_js_python.py                  # seed 321, 10 000 links
python tools/fuzz_js_python.py -n 50000 --seed 7 --json report.json
```

Result on 2026-12-20 (seed 321, Python 3.13.5, Node.js v20.19.5, Windows 11):

| links | distinct | accepted | rejected | crashes | disagreements |
|---:|---:|---:|---:|---:|---:|
| 10 000 | 9 577 | 1 326 | 8 674 | 0 | 0 |

Among the accepted links, 959 carry at least one text warning
(`TEXT_INVISIBLE_CHAR` 569, `TEXT_EMBEDDED_ADDRESS` 319, `TEXT_BIDI_CONTROL`
249, `TEXT_MIXED_SCRIPT` 205, `LABEL_TOO_LONG` 57); `--shielded-only` flags 669
and `--require-orchard` 1 232. The rejected links cover 29 of the 30 error
codes. Python takes 0.5 s and Node 0.7 s, so `tests/test_fuzz.py` runs the
full 10 000 on every test run (`ZIP321_FUZZ_LINKS` sets another count).

**Finding, fixed:** the two disagreed on a label or message that starts with
U+FEFF (`message=%EF%BB%BF...`). `TextDecoder` removes a leading byte order mark
unless `ignoreBOM` is set, so JavaScript returned `"Shop"` where Python
returned `"\ufeffShop"`, and the page hid an invisible character from the
payer. Found by the text safety cross-check while this fuzzer was written;
with the old decoder the 10 000-link run reports 43 disagreements, all of this
kind. `web/zip321.js`, `web/invoice.js` and `web/app.js` now keep the mark;
regression test `test_js_keeps_a_leading_byte_order_mark_like_python`.

## Generated corpus through every local parser (`python -m zip321 fuzz`)

`zip321/fuzz.py` builds links from ZIP 321 pieces instead of mutating vectors, so the
address checksums stay valid and the accepting paths of every parser get real input.
47 classes (duplicate `amount`, `address`, `memo`, `label`; case variants such as
`AMOUNT`; indexes `.0`, `.01`, `.10000`, `.9999`, gaps; percent-encoding in names,
amounts, addresses and memos; amounts from 0 to above 21 000 000 ZEC; memos on
transparent and TEX addresses; 512 and 513-byte memos; `req-` and unknown parameters;
`ZCASH:`, `zcash://`, fragments, other schemes, mixed networks; valid 1-3 payment
links). Each case carries the verdict ZIP 321 requires where the grammar settles it.
Parsers: this package, `web/zip321.js`, and `zcash-zip321`, `@z-labs/zip321`,
`@zcash-app/sdk` when installed under `tools/conformance/js` (nothing is downloaded).

Run of 2026-12-20, seed 321: [fuzz-2026-12-20.txt](runs/fuzz-2026-12-20.txt),
every finding with its shortest link and each parser's answer in
[fuzz-2026-12-20.json](runs/fuzz-2026-12-20.json). 10 000 cases (7 483 distinct), 5
parsers, 77 findings, none against this kit. The command exits 1 if a finding is
against either of the kit's parsers, so it can run in CI.

## Differential runs against other parsers (`tools/fuzz_differential.py`)

The same mutation (seed 321, 3 000 mutants, 2 989 distinct) through each
parser's adapter. Most mutants break an address checksum, so most are rejected
by every parser with address checks.

| parser | both accept | both reject | disagree | adapter crashes |
|---|---:|---:|---:|---:|
| `zip321` crate 0.11.0 (Rust) | 65 | 2 912 | 14 | 0 |
| `zcash-zip321` 0.1.1 (npm) | 72 | 2 915 | 2 | 0 |
| Unstoppable Wallet `AddressUriParser` | 59 | 1 511 | 1 419 | 0 |

What the disagreements are:

- **Rust crate (14).** 9: the crate rejects a valueless unknown parameter
  (`?amount=1&fag`, `?memoSGkhA`), which the ZIP 321 grammar allows
  (`otherparam = paramname [ paramindex ] [ "=" *qchar ]`); 2: uppercase
  Sapling address returned in lowercase (output form only); 1 each: `zcash:`,
  `zcash:?` (empty request accepted), `amount=1&Amount=2` (case reading). No
  class that the conformance vectors had not already shown.
- **`zcash-zip321` (2).** Both are the ZIP 316 revision 2 `tutest` prefix,
  which the package does not know. Same as the vector result.
- **Unstoppable Wallet (1 419).** 768 are address content (checksum,
  characters such as `+`, `:` or `~` inside the address) that this layer does
  not check, and 257 are other schemes (`acash:`, `zcas.:`) that the generic
  parser accepts by design. The rest repeat the vector findings at scale:
  `#` and `/` in the link (145), invalid names and indices (133),
  `zcash://` (8), percent-encoding outside label/message (37), for example
  `amount=1%30` read as **10 ZEC** and `%61mount=1` read as `amount`,
  non-canonical and 513-byte memos (15), case duplicates (13), missing or
  empty addresses (17), `label=%FF` (9), and 2 single cases (`zcash:?`, a
  empty `AMOUNT=`). In the other direction (15) it
  rejects binary memos and valueless unknown parameters that ZIP 321 allows.
  The `amount=1%30` case is the most important one for a wallet: the link
  shows `1%30` and the wallet would ask for 10 ZEC.

Reproduce (after building the adapters as in CONFORMANCE.md):

```sh
python tools/fuzz_differential.py -n 3000 -- tools/conformance/rust/target/release/zip321-conformance-adapter
python tools/fuzz_differential.py -n 3000 -- node tools/conformance/js/zcash_zip321_adapter.mjs
python tools/fuzz_differential.py -n 3000 -- java -cp "build/uw/uw-adapter.jar;build/uw/libs/*" zip321kit.uwadapter.AdapterKt
```

## Not done

- No coverage-guided fuzzing (Atheris, cargo-fuzz); the mutations are random
  edits of the vectors plus hypothesis generation.
- The mutations rarely keep an address checksum valid, so the accepting paths
  of the other parsers get fewer inputs than the rejecting ones (59-72 accepted
  links per run).
- `@z-labs/zip321` was not fuzzed differentially; its vector result already
  shows it does not validate most of the rules.

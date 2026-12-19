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

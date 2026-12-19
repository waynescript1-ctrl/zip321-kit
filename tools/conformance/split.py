"""Sort every mismatch in tools/conformance/results/ by what the ZIP 321 text says about it.

    python tools/conformance/split.py            # Markdown tables for docs/CONFORMANCE.md

Three kinds:

* ``must``    - breaks the spec: the parser accepted what a MUST / MUST NOT (or the grammar, which
                "MUST NOT be accepted" when it does not parse) forbids;
* ``should``  - misses a SHOULD, or refuses a URI the ZIP allows (no MUST is broken, but a link
                fails that the text expects to work, or a check the text recommends is skipped);
* ``reading`` - our stricter reading: the vector decides something the ZIP 321 text does not.

Each vector that any parser failed has exactly one kind and one rule; ``RULES`` quotes the ZIP text.
tests/test_conformance_split.py fails if a result file has a mismatch this table does not cover.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

RESULTS = Path(__file__).resolve().parent / "results"

# rule -> (kind, quotation from ZIP 321, or what decides it when the ZIP is silent)
RULES: dict[str, tuple[str, str]] = {
    "grammar": ("must", "\"Purported ZIP 321 URIs that cannot be parsed according to the above grammar MUST NOT "
                        "be accepted.\""),
    "pct": ("must", "\"this grammar does not allow percent encoding outside the productions that use `qchar`\" "
                    "(+ the grammar MUST NOT)"),
    "need-address": ("must", "\"If there are any non-address parameters having a given `paramindex`, then the URI "
                             "MUST contain an address parameter having that `paramindex`.\""),
    "leading-zero": ("must", "\"A `paramindex` MUST NOT have leading zero(s).\""),
    "amount-max": ("must", "\"The amount MUST NOT be greater than 21000000 ZEC\""),
    "memo-512": ("must", "\"The decoded memo contents MUST NOT exceed 512 bytes\""),
    "memo-transparent": ("must", "\"Parsers MUST consider the entire URI invalid if the address associated with the "
                                 "same `paramindex` does not permit the use of memos (i.e. it is a transparent "
                                 "address).\""),
    "req-unknown": ("must", "\"If a parser does not recognize any variables which are prefixed with a `req-`, it MUST "
                            "consider the entire URI invalid.\""),
    "sprout": ("must", "\"Sprout addresses MUST NOT be supported in payment requests.\""),
    "asset-orchard": ("must", "\"a payment request for a Custom Asset MUST use a Unified Address that encodes at least "
                              "one Orchard receiver.\""),
    "asset-amount": ("must", "\"A URI containing both an `amount` parameter and a `req-asset` parameter at the same "
                             "`paramindex` MUST be rejected.\""),
    "duplicate": ("must", "\"There MUST NOT be more than one occurrence of a given parameter and paramindex.\""),
    "amount-format": ("must", "\"both the whole number and the decimal fraction MUST be nonempty. No other separators "
                              "... are permitted.\" (and the grammar: digits only, no sign or exponent)"),
    "amount-decimals": ("must", "\"There MUST NOT be more than 8 digits in the decimal fraction.\""),
    "memo-alphabet": ("must", "memo is base64url \"with padding omitted. Implementations MUST NOT accept the characters "
                              "+, /, and =.\""),
    "plus-literal": ("should", "grammar: `+` is a `qchar`, a literal character; ZIP 321 has no form encoding, so reading it "
                             "as a space changes the label the payer sees"),
    "address-check": ("should", "\"Implementations SHOULD check that each instance of `zcashaddress` is a valid string "
                                "encoding of an address\" (for UAs ZIP 316's own rules then apply)"),
    "network": ("should", "\"If the context of whether the payment URI is intended for Testnet or Mainnet is "
                          "available, then each address SHOULD be checked to be for the correct network.\""),
    "asset-decode": ("should", "\"implementations MUST use the version value to determine how to decode the "
                               "remainder\": rejecting an unknown version or a short value follows from it, the ZIP "
                               "does not say so in words"),
    "other-ignored": ("should", "grammar `otherparam = paramname [ paramindex ] [ \"=\" *qchar ]`, and unknown "
                                "parameters \"SHOULD be ignored\": refused although allowed"),
    "empty-param": ("should", "grammar `zcashparam = [ ... ]` (every alternative optional), so `&&` and a bare `?` "
                              "parse: refused although allowed"),
    "multi": ("should", "\"Implementations SHOULD construct a single transaction that pays all of the specified "
                        "instances of `zcashaddress`.\" Refused on purpose by single-payment wallets; org.zecdev:zip321 refuses "
                        "sparse indices (`TooManyPayments`) and returns payments in link order, not index order"),
    "memo-empty": ("should", "grammar `memoparam = \"memo\" [ paramindex ] \"=\" *base64url` allows an empty value "
                             "(an empty memo); read as no memo"),
    "memo-binary": ("should", "grammar `memoparam = \"memo\" [ paramindex ] \"=\" *base64url`, \"Contents for the "
                              "Zcash shielded memo field\": no text requirement, a binary memo is allowed"),
    "abnf-case": ("reading", "ZIP 321 is silent; we read its ABNF literals as case-insensitive (RFC 5234 §2.3) and "
                             "the scheme as case-insensitive (RFC 3986 §3.1). A case-sensitive parser is also "
                             "defensible (`AMOUNT` then parses as an unknown `otherparam`)"),
    "mixed-networks": ("reading", "ZIP 321 is silent; we reject one request that pays both networks"),
    "noncanonical-memo": ("reading", "ZIP 321 says only \"base64url ... with padding omitted\"; RFC 4648 §3.5 lets a "
                                     "decoder accept or reject non-zero pad bits. We reject (one memo, one encoding)"),
    "zero-amount": ("reading", "the grammar allows `amount=0`; two other parsers refuse a zero transparent output "
                               "(consensus). Open question"),
    "no-payments": ("reading", "`zcash:?` parses; the ZIP describes a request \"having one or more payments\" but "
                               "states no MUST for zero"),
    "memo-decode": ("reading", "a base64url value of length 1 mod 4 decodes to no byte string; the ZIP does not say "
                               "what to do, we refuse it"),
    "label-utf8": ("reading", "ZIP 321 does not say labels are UTF-8; we reject bytes that are not"),
    "zip316-rev2": ("reading", "ZIP 316 revision 2 is a draft"),
    "erratum": ("reading", "our erratum to the ZIP's own example (zips#1604, open): the published value is 99 "
                           "characters, not 100"),
    "no-req-asset": ("reading", "the parser does not implement `req-asset`; rejecting it is what the `req-` MUST asks"),
    "output-form": ("reading", "an all-uppercase address (ZIP 173 allows it, for QR alphanumeric mode): the crate "
                            "accepts it and returns it lower-cased; org.zecdev:zip321 refuses it"),
    "not-zcash": ("reading", "a generic multi-scheme parser accepts `bitcoin:` by design; out of scope"),
}

# vector id -> rule (only vectors some parser failed)
VECTOR_RULE: dict[str, str] = {
    # must
    "empty-request": "grammar", "label-bad-escape": "grammar", "label-truncated-escape": "grammar",
    "zip-invalid-authority": "grammar", "index-empty": "grammar", "index-nonnumeric": "grammar",
    "index-negative": "grammar", "label-slash": "grammar", "label-equals": "grammar", "label-space": "grammar",
    "fragment": "grammar", "name-starts-digit": "grammar", "name-underscore": "grammar",
    "path-bad-char": "grammar", "zip-invalid-index-zero": "grammar",
    "zip-invalid-pct-in-amount": "pct", "zip-invalid-pct-in-name": "pct", "zip-invalid-pct-in-address": "pct",
    "memo-pct": "pct",
    "empty-address-param": "need-address", "empty-address-1": "need-address", "amount-only": "need-address",
    "unknown-only": "need-address", "unknown-optional-needs-address": "need-address",
    "zip-invalid-missing-address-0": "need-address", "zip-invalid-missing-address-1": "need-address",
    "index-leading-zero": "leading-zero",
    "amount-invalid-21000000.00000001": "amount-max", "amount-invalid-99999999999": "amount-max",
    "memo-513": "memo-512",
    "memo-to-t1": "memo-transparent", "memo-to-t2": "memo-transparent", "memo-to-t3": "memo-transparent",
    "memo-to-tm": "memo-transparent", "memo-to-tex": "memo-transparent", "memo-to-textest": "memo-transparent",
    "memo-to-transparent-index-2": "memo-transparent", "memo-empty-to-transparent": "memo-transparent",
    "req-unknown": "req-unknown", "req-unknown-indexed": "req-unknown",
    "addr-sprout": "sprout",
    "zip-invalid-asset-sapling": "asset-orchard", "asset-ua-no-orchard": "asset-orchard",
    "asset-sapling": "asset-orchard",
    "asset-with-amount": "asset-amount",
    "zip-invalid-duplicate-amount": "duplicate", "zip-invalid-duplicate-amount-1": "duplicate",
    "unknown-duplicate": "duplicate", "dup-path-and-param": "duplicate", "dup-memo": "duplicate",
    "dup-label": "duplicate", "dup-address-1": "duplicate",
    "amount-invalid-50,000.00": "amount-format", "amount-invalid-50,00": "amount-format",
    "amount-invalid-50.": "amount-format", "amount-invalid-.5": "amount-format", "amount-invalid-empty": "amount-format",
    "amount-invalid--1": "amount-format", "amount-invalid-+1": "amount-format", "amount-invalid-1e3": "amount-format",
    "amount-invalid-1.2.3": "amount-format", "amount-invalid-0x10": "amount-format",
    "amount-invalid-0.123456789": "amount-decimals",
    "memo-padded": "memo-alphabet", "memo-padded-2": "memo-alphabet", "memo-plus": "memo-alphabet",
    "memo-slash": "memo-alphabet",
    "req-unknown-valueless": "req-unknown",
    "valueless-address": "grammar", "valueless-amount": "grammar", "valueless-memo": "grammar",
    "valueless-label": "grammar", "valueless-message": "grammar", "valueless-amount.1": "grammar",
    "asset-valueless": "grammar", "index-five-digits": "grammar",
    "label-plus-literal": "plus-literal",
    # should / refused although allowed
    "addr-sapling-mixedcase": "address-check", "addr-t1-checksum": "address-check",
    "addr-zs-checksum": "address-check", "addr-ua-checksum": "address-check",
    "addr-sapling-bech32m": "address-check", "addr-garbage": "address-check", "addr-btc": "address-check",
    "addr-ua-transparent-only": "address-check", "addr-ua-p2pkh-and-p2sh": "address-check",
    "addr-ua-descending": "address-check", "addr-ua-wrong-padding": "address-check",
    "network-context-mismatch": "network",
    "asset-version-1": "asset-decode", "asset-short": "asset-decode",
    "unknown-optional-valueless": "other-ignored",
    "empty-params-between": "empty-param", "empty-query": "empty-param",
    "zip-valid-two-recipients": "multi", "multi-sparse-indices": "multi", "multi-order-free": "multi",
    "multi-path-plus-indexed": "multi",
    "memo-512": "memo-binary", "memo-dash-underscore": "memo-binary",
    "memo-empty": "memo-empty",
    # our reading
    "scheme-uppercase": "abnf-case", "key-uppercase": "abnf-case", "key-case-duplicate": "abnf-case",
    "addr-mixed-networks": "mixed-networks",
    "memo-noncanonical": "noncanonical-memo",
    "amount-valid-0": "zero-amount",
    "no-payments": "no-payments", "no-payments-amps": "no-payments",
    "label-bad-utf8": "label-utf8",
    "memo-bad-length": "memo-decode",
    "addr-ua-rev2-tu-memo": "zip316-rev2", "addr-ua-rev2-zu-transparent": "zip316-rev2",
    "addr-ua-rev2-tu-transparent": "zip316-rev2",
    "zip-valid-assets-as-published": "erratum",
    "zip-valid-assets-fixed": "no-req-asset", "asset-ua-orchard": "no-req-asset",
    "addr-sapling-uppercase": "output-form",
    "not-zcash": "not-zcash",
}

KINDS = (("must", "breaks the spec (MUST)"), ("should", "misses a SHOULD / refuses an allowed URI"),
         ("reading", "our stricter reading"))


def load() -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(RESULTS.glob("*.json"))]


def split(report: dict) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {k: [] for k, _ in KINDS}
    for o in report["outcomes"]:
        if not o["passed"]:
            out[RULES[VECTOR_RULE[o["id"]]][0]].append(o["id"])
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    reports = load()
    print("| parser | passed | " + " | ".join(label for _, label in KINDS) + " |")
    print("|---|---:|" + "---:|" * len(KINDS))
    for r in reports:
        s = split(r)
        print(f"| {r['parser']} | {r['passed']}/{r['total']} | " + " | ".join(str(len(s[k])) for k, _ in KINDS) + " |")
    print()
    for kind, label in KINDS:
        print(f"#### {label}\n")
        print("| rule (ZIP 321 text) | vectors | failed by |")
        print("|---|---|---|")
        for rule, (k, quote) in RULES.items():
            if k != kind:
                continue
            ids = sorted(v for v, r in VECTOR_RULE.items() if r == rule)
            who = sorted({r["parser"] for r in reports for o in r["outcomes"] if o["id"] in ids and not o["passed"]})
            print(f"| {quote} | " + ", ".join(f"`{i}`" for i in ids) + " | " + "; ".join(who) + " |")
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())

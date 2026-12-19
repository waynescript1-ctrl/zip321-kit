"""Generate zip321/vectors/zip321-vectors.json.

Expected outcomes are written by hand below, from the text of ZIP 321 / 316 /
320. The script only computes *addresses* (from official test-vector bytes and
the encoders, which are themselves checked against the official vectors in
tests/) and memo bytes (with the stdlib ``base64`` module, independently of
the library's own decoder). Run:  python tools/make_vectors.py
"""

from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from zip321.address import encode_sapling, encode_tex, encode_transparent, encode_unified  # noqa: E402
from zip321.encoding import base58check_encode, bech32_encode  # noqa: E402
from zip321.f4jumble import f4jumble  # noqa: E402

UA_TV = json.loads((ROOT / "tests" / "data" / "unified_address.json").read_text())[2:]


def tv(pred):
    return next(r for r in UA_TV if pred(r))


row_ps = tv(lambda r: r[0] and r[2] and not r[3] and r[4] is None)  # p2pkh + sapling
row_pso = tv(lambda r: r[0] and r[2] and r[3] and r[4] is None)  # p2pkh + sapling + orchard
PKH = bytes.fromhex(row_ps[0])
SAP = bytes.fromhex(row_ps[2])
ORC = bytes.fromhex(row_pso[3])

# --- addresses ---------------------------------------------------------------
T1 = "t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC"  # ZIP 320 example
TEX = "tex1s2rt77ggv6q989lr49rkgzmh5slsksa9khdgte"  # ZIP 320 example (same key hash)
TM = "tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU"  # ZIP 321 example
ZTS = "ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez"  # ZIP 321
T3 = encode_transparent("p2sh", "main", PKH)
T2 = encode_transparent("p2sh", "test", PKH)
ZS = encode_sapling("main", SAP)
TEXTEST = encode_tex("test", PKH)
U_PS = row_ps[6]  # official mainnet UA, no Orchard receiver
U_PSO = row_pso[6]  # official mainnet UA with Orchard
UTEST_SO = encode_unified("utest", {2: SAP, 3: ORC})
UTEST_S = encode_unified("utest", {2: SAP})
U_ONLY_T = encode_unified("u", {0: PKH})  # rev 0 must have a shielded receiver
TUTEST_T = encode_unified("tutest", {0: PKH})  # rev 2 'tu' may be transparent-only
ZUTEST_T = encode_unified("zutest", {0: PKH, 2: SAP})  # 'zu' must not have transparent
U_BOTH_T = encode_unified("u", {0: PKH, 1: PKH, 2: SAP})
_raw = bytes([3, 43]) + ORC + bytes([2, 43]) + SAP + b"u".ljust(16, b"\x00")  # descending order
U_DESC = bech32_encode("u", f4jumble(_raw), "bech32m")
_raw = bytes([2, 43]) + SAP + bytes([3, 43]) + ORC + b"u".ljust(16, b"\x00")  # padding for 'u'
UTEST_WRONGPAD = bech32_encode("utest", f4jumble(_raw), "bech32m")
ZS_BECH32M = bech32_encode("zs", SAP, "bech32m")
SPROUT = base58check_encode(bytes([0x16, 0x9A]) + bytes(range(64)))


def corrupt(addr: str) -> str:
    i = len(addr) - 3
    alt = "q" if addr[i] != "q" else "p"
    if addr.startswith("t"):
        alt = "2" if addr[i] != "2" else "3"
    return addr[:i] + alt + addr[i + 1 :]


def memo_hex(b64: str) -> str:
    return base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4)).hex()


def txt(s: str) -> str:
    return s.encode().hex()


ASSET_ID = bytes.fromhex(
    "0000deadbeefdeadbeefdeadbeefdeadbeefdeadbeefdeadbeefdeadbeefdeadbeef"
    "11223344556677889900aabbccddeeff00112233445566778899aabbccddeeff"
)
ASSET_10055 = "AEcnAAAAAAAAAADerb7v3q2-796tvu_erb7v3q2-796tvu_erb7v3q2-7xEiM0RVZneImQCqu8zd7v8AESIzRFVmd4iZqrvM3e7_"
ASSET_ZIP_BROKEN = "AJAIAwAAAAAAADerb7v3q2-796tvu_erb7v3q2-796tvu_erb7v3q2-7xEiM0RVZneImQCqu8zd7v8AESIzRFVmd4iZqrvM3e7_"
ASSET_250000 = base64.urlsafe_b64encode(b"\x00" + (250000).to_bytes(8, "little") + ASSET_ID).decode().rstrip("=")
ASSET_V1 = base64.urlsafe_b64encode(b"\x01" + (5).to_bytes(8, "little") + ASSET_ID).decode().rstrip("=")
ASSET_SHORT = base64.urlsafe_b64encode(b"\x00" + (5).to_bytes(8, "little") + ASSET_ID[:-1]).decode().rstrip("=")
UA_PH1 = "utest1qpsw0d7s6e5t7dv8x8yyw5e4v4jh8p5kux6g5v4kthh0nngwh2c5ue2x8p3wxy7qsqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqq7egr7p"
UA_PH2 = "utest1qplk9cnv5u2r0z8a3g7yyjv4x3v5h4d0nx3uq36zj2u4p6h9ty4g8r9xk2q0d2n7qqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqq4u3aq"

M512 = base64.urlsafe_b64encode(b"\xf6" + b"a" * 511).decode().rstrip("=")
M513 = base64.urlsafe_b64encode(b"a" * 513).decode().rstrip("=")

V: list[dict] = []


def ok(id_, uri, payments, why, tags=(), **extra):
    V.append({"id": id_, "uri": uri, "valid": True, "payments": payments, "why": why, "tags": list(tags), **extra})


def bad(id_, uri, error, why, tags=(), **extra):
    V.append({"id": id_, "uri": uri, "valid": False, "error": error, "why": why, "tags": list(tags), **extra})


def P(index, address, amount_zat=None, memo_hex=None, label=None, message=None, **kw):
    d = {"index": index, "address": address, "amount_zat": amount_zat, "memo_hex": memo_hex, "label": label, "message": message}
    d.update(kw)
    return d


ZIP = ("zip-321-example",)
PR = ("unstoppable-pr",)

# ---------------------------------------------------------------- ZIP 321 examples (verbatim)
ok("zip-valid-sapling-memo",
   f"zcash:{ZTS}?amount=1&memo=VGhpcyBpcyBhIHNpbXBsZSBtZW1vLg&message=Thank%20you%20for%20your%20purchase",
   [P(0, ZTS, "100000000", txt("This is a simple memo."), None, "Thank you for your purchase")],
   "ZIP 321 valid example 1.", ZIP)
ok("zip-valid-two-recipients",
   f"zcash:?address={TM}&amount=123.456&address.1={ZTS}&amount.1=0.789&memo.1=VGhpcyBpcyBhIHVuaWNvZGUgbWVtbyDinKjwn6aE8J-PhvCfjok",
   [P(0, TM, "12345600000"), P(1, ZTS, "78900000", memo_hex("VGhpcyBpcyBhIHVuaWNvZGUgbWVtbyDinKjwn6aE8J-PhvCfjok"))],
   "ZIP 321 valid example 2: transparent + Sapling, Unicode memo.", ZIP)
bad("zip-valid-assets-as-published",
    f"zcash:?address={UA_PH1}&req-asset={ASSET_10055}&address.1={UA_PH2}&req-asset.1={ASSET_ZIP_BROKEN}",
    "INVALID_ASSET",
    "ZIP 321 labels this example valid, but req-asset.1 is 99 characters: 99 mod 4 = 3 gives 74 bytes (not 75) with "
    "non-zero unused bits, so it is not canonical unpadded base64url of a version-0 asset. The fixed vector is "
    "'zip-valid-assets-fixed'.", ZIP + ("placeholder-address", "erratum"))
ok("zip-valid-assets-fixed",
   f"zcash:?address={UA_PH1}&req-asset={ASSET_10055}&address.1={UA_PH2}&req-asset.1={ASSET_250000}",
   [P(0, UA_PH1, asset={"version": 0, "value": "10055", "asset_id_hex": ASSET_ID.hex()}),
    P(1, UA_PH2, asset={"version": 0, "value": "250000", "asset_id_hex": ASSET_ID.hex()})],
   "ZIP 321 asset example with req-asset.1 re-encoded for 250000 units as the text describes.",
   ZIP + ("placeholder-address",))
bad("zip-invalid-missing-address-0",
    f"zcash:?amount=3491405.05201255&address.1={ZTS}&amount.1=5740296.87793245",
    "MISSING_ADDRESS", "ZIP 321: no address for the empty paramindex.", ZIP)
bad("zip-invalid-missing-address-1",
    f"zcash:?address={TM}&amount=1&amount.1=2&address.2={ZTS}",
    "MISSING_ADDRESS", "ZIP 321: amount.1 without address.1.", ZIP)
bad("zip-invalid-index-zero",
    f"zcash:?address.0={ZTS}&amount.0=2", "INVALID_PARAM_INDEX", "ZIP 321: leading zero in paramindex.", ZIP)
bad("zip-invalid-duplicate-amount",
    f"zcash:?amount=1.234&amount=2.345&address={TM}", "DUPLICATE_PARAM", "ZIP 321: duplicate amount.", ZIP)
bad("zip-invalid-duplicate-amount-1",
    f"zcash:?amount.1=1.234&amount.1=2.345&address.1={TM}", "DUPLICATE_PARAM", "ZIP 321: duplicate amount.1.", ZIP)
bad("zip-invalid-pct-in-amount", f"zcash:{TM}?amount=1%30", "PERCENT_NOT_ALLOWED", "ZIP 321: % in amount.", ZIP)
bad("zip-invalid-pct-in-name", f"zcash:{TM}?%61mount=1", "PERCENT_NOT_ALLOWED", "ZIP 321: % in parameter name.", ZIP)
bad("zip-invalid-pct-in-address", "zcash:%74mEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU?amount=1", "PERCENT_NOT_ALLOWED",
    "ZIP 321: % in address.", ZIP)
bad("zip-invalid-authority", f"zcash://{TM}?amount=1", "AUTHORITY_NOT_ALLOWED", "ZIP 321: no '//'.", ZIP)
bad("zip-invalid-asset-sapling", f"zcash:?address={ZTS}&amount=5&req-asset=not@valid!chars", "INVALID_ASSET",
    "ZIP 321: Sapling + req-asset, bad base64url, amount together with req-asset (any of the three rejects it).", ZIP)

# ---------------------------------------------------------------- amounts (ZIP 321 "ZEC Transfer Amount")
for v, zat in (("50.00", "5000000000"), ("50", "5000000000"), ("050", "5000000000"), ("0.5", "50000000"),
               ("00.500", "50000000"), ("0", "0"), ("0.00000001", "1"), ("21000000", "2100000000000000"),
               ("21000000.00000000", "2100000000000000"), ("0000000000000000000001", "100000000")):
    ok(f"amount-valid-{v}", f"zcash:{T1}?amount={v}", [P(0, T1, zat)], f"amount={v} is {zat} zatoshi.", ("amount",))
for v, err in (("50,000.00", "INVALID_AMOUNT"), ("50,00", "INVALID_AMOUNT"), ("50.", "INVALID_AMOUNT"),
               (".5", "INVALID_AMOUNT"), ("0.123456789", "AMOUNT_TOO_MANY_DECIMALS"), ("", "INVALID_AMOUNT"),
               ("-1", "INVALID_AMOUNT"), ("+1", "INVALID_AMOUNT"), ("1e3", "INVALID_AMOUNT"), ("1.2.3", "INVALID_AMOUNT"),
               ("21000000.00000001", "AMOUNT_TOO_LARGE"), ("99999999999", "AMOUNT_TOO_LARGE"), ("0x10", "INVALID_AMOUNT"),
               ("１", "INVALID_CHARACTER")):
    bad(f"amount-invalid-{v or 'empty'}", f"zcash:{T1}?amount={v}", err, f"amount={v!r} must be rejected.", ("amount", *PR))

# ---------------------------------------------------------------- memo
ok("memo-unpadded-2", f"zcash:{ZS}?memo=SGk", [P(0, ZS, memo_hex=txt("Hi"))], "Unpadded base64url (length 3).", ("memo", *PR))
ok("memo-empty", f"zcash:{ZS}?memo=", [P(0, ZS, memo_hex="")], "An empty memo value is allowed by the grammar.", ("memo",))
ok("memo-512", f"zcash:{ZS}?memo={M512}", [P(0, ZS, memo_hex=memo_hex(M512))], "Exactly 512 bytes is allowed.", ("memo",))
ok("memo-dash-underscore", f"zcash:{ZS}?memo=-_-_", [P(0, ZS, memo_hex=memo_hex("-_-_"))], "base64url uses - and _.", ("memo",))
bad("memo-513", f"zcash:{ZS}?memo={M513}", "MEMO_TOO_LONG", "513 bytes is too long.", ("memo",))
bad("memo-padded", f"zcash:{ZS}?memo=SGk=", "INVALID_MEMO", "'=' padding must be rejected.", ("memo", *PR))
bad("memo-padded-2", f"zcash:{ZS}?memo=SA==", "INVALID_MEMO", "'==' padding must be rejected.", ("memo", *PR))
bad("memo-plus", f"zcash:{ZS}?memo=a+b_", "INVALID_MEMO", "'+' is standard base64, not base64url.", ("memo", *PR))
bad("memo-slash", f"zcash:{ZS}?memo=a/b_", "INVALID_MEMO", "'/' is standard base64, not base64url.", ("memo", *PR))
bad("memo-bad-length", f"zcash:{ZS}?memo=SGkhA", "INVALID_MEMO", "Length 1 mod 4 cannot be base64.", ("memo",))
bad("memo-noncanonical", f"zcash:{ZS}?memo=SGl", "INVALID_MEMO", "Unused bits are not zero (two strings would decode to the same memo).", ("memo",))
bad("memo-pct", f"zcash:{ZS}?memo=SG%6B", "PERCENT_NOT_ALLOWED", "Percent-encoding is not allowed in memo.", ("memo",))
for name, addr in (("t1", T1), ("t3", T3), ("tm", TM), ("t2", T2), ("tex", TEX), ("textest", TEXTEST)):
    bad(f"memo-to-{name}", f"zcash:{addr}?memo=SGk", "MEMO_ON_TRANSPARENT",
        f"A memo to a transparent ({name}) address makes the whole URI invalid.", ("memo", *PR))
bad("memo-to-transparent-index-2", f"zcash:?address={ZS}&memo=SGk&address.2={T1}&memo.2=SGk", "MEMO_ON_TRANSPARENT",
    "The rule applies per paramindex.", ("memo", "multi", *PR))
bad("memo-empty-to-transparent", f"zcash:{T1}?memo=", "MEMO_ON_TRANSPARENT", "Even an empty memo parameter.", ("memo", *PR))
ok("memo-to-ua", f"zcash:{U_PSO}?amount=0.1&memo=SGk", [P(0, U_PSO, "10000000", txt("Hi"))],
   "A UA with shielded receivers can receive a memo.", ("memo", "unified"))

# ---------------------------------------------------------------- req- and unknown params
bad("req-unknown", f"zcash:{ZS}?amount=1&req-futurefeature=1", "UNKNOWN_REQUIRED_PARAM", "Unknown req- param.", PR)
bad("req-unknown-valueless", f"zcash:{ZS}?amount=1&req-x", "UNKNOWN_REQUIRED_PARAM", "Unknown req- param without value.", PR)
bad("req-unknown-indexed", f"zcash:?address.1={ZS}&amount.1=1&req-x.1=y", "UNKNOWN_REQUIRED_PARAM", "Indexed unknown req- param.", PR)
ok("unknown-optional", f"zcash:{ZS}?amount=1&futurefeature=a%20b", [P(0, ZS, "100000000", other_params={"futurefeature": "a b"})],
   "Unknown params without req- are ignored.", PR)
ok("unknown-optional-valueless", f"zcash:{ZS}?amount=1&flag", [P(0, ZS, "100000000", other_params={"flag": None})],
   "otherparam may have no value.", PR)
bad("unknown-optional-needs-address", f"zcash:{ZS}?foo.3=x", "MISSING_ADDRESS",
    "Any non-address param at an index needs an address at that index.", ())
bad("unknown-duplicate", f"zcash:{ZS}?foo=1&foo=2", "DUPLICATE_PARAM", "Duplicates are forbidden for every parameter.", PR)

# ---------------------------------------------------------------- duplicates / valueless / empty
bad("dup-path-and-param", f"zcash:{ZS}?address={ZS}", "DUPLICATE_PARAM", "Path address equals address=.", PR)
bad("dup-memo", f"zcash:{ZS}?memo=SGk&memo=SGk", "DUPLICATE_PARAM", "Duplicate memo.", PR)
bad("dup-label", f"zcash:{ZS}?label=a&label=b", "DUPLICATE_PARAM", "Duplicate label.", PR)
bad("dup-address-1", f"zcash:?address.1={ZS}&address.1={T1}", "DUPLICATE_PARAM", "Duplicate address.1.", PR)
for k in ("address", "amount", "memo", "label", "message", "amount.1"):
    pre = f"zcash:{ZS}?" if k != "address" else "zcash:?"
    tail = f"&address.1={ZS}" if k == "amount.1" else ""
    bad(f"valueless-{k}", f"{pre}{k}{tail}", "VALUELESS_PARAM", f"'{k}' without '=value' must be rejected.", PR)
bad("empty-address-param", "zcash:?address=&amount=1", "EMPTY_ADDRESS", "Empty recipient.", PR)
bad("empty-address-1", f"zcash:{ZS}?address.1=&amount.1=1", "EMPTY_ADDRESS", "Empty indexed recipient.", PR)
bad("empty-request", "zcash:", "EMPTY_REQUEST", "Nothing after the scheme.", PR)
bad("no-payments", "zcash:?", "NO_PAYMENTS", "No payment at all.", PR)
bad("no-payments-amps", "zcash:?&&", "NO_PAYMENTS", "Only empty params.", PR)
bad("amount-only", "zcash:?amount=1", "MISSING_ADDRESS", "Amount without recipient.", PR)
bad("unknown-only", "zcash:?foo=bar", "MISSING_ADDRESS", "Unknown param without recipient.", PR)

# ---------------------------------------------------------------- paramindex / multi-payment
ok("multi-sparse-indices", f"zcash:?address.5={ZS}&amount.5=1&address.9999={U_PSO}&amount.9999=2",
   [P(5, ZS, "100000000"), P(9999, U_PSO, "200000000")], "Indices need not be sequential; max 4 digits.", ("multi", *PR))
ok("multi-order-free", f"zcash:?amount.2=0.5&memo.2=SGk&address.2={ZS}&address={T1}&amount=1",
   [P(0, T1, "100000000"), P(2, ZS, "50000000", txt("Hi"))], "Parameter order has no significance.", ("multi", *PR))
ok("multi-path-plus-indexed", f"zcash:{T1}?amount=1&address.1={T3}&amount.1=2",
   [P(0, T1, "100000000"), P(1, T3, "200000000")], "Path address is payment 0.", ("multi",))
bad("index-five-digits", f"zcash:?address.10000={ZS}", "INVALID_PARAM_INDEX", "paramindex has at most 4 digits.", ("multi", *PR))
bad("index-leading-zero", f"zcash:?address.01={ZS}", "INVALID_PARAM_INDEX", "Leading zero.", ("multi", *PR))
bad("index-empty", f"zcash:?address.={ZS}", "INVALID_PARAM_INDEX", "Dot without digits.", ("multi", *PR))
bad("index-nonnumeric", f"zcash:?address.a={ZS}", "INVALID_PARAM_NAME", "Index must be digits.", ("multi",))
bad("index-negative", f"zcash:?address.-1={ZS}", "INVALID_PARAM_NAME", "Index must be digits.", ("multi",))

# ---------------------------------------------------------------- label / message text
ok("label-utf8", f"zcash:{ZS}?label=Caf%C3%A9&message=%D0%A1%D0%BF%D0%B0%D1%81%D0%B8%D0%B1%D0%BE",
   [P(0, ZS, label="Café", message="Спасибо")], "Percent-encoded UTF-8.", ("text",))
ok("label-encoded-amp-equals", f"zcash:{ZS}?amount=1&label=Tom%26Jerry%3D1&message=a%3Fb%23c%25",
   [P(0, ZS, "100000000", label="Tom&Jerry=1", message="a?b#c%")],
   "Encoded '&', '=', '?', '#', '%' inside text must not split the query or end the URI.", ("text", *PR))
ok("label-plus-literal", f"zcash:{ZS}?label=A+B", [P(0, ZS, label="A+B")], "'+' is a literal plus, not a space.", ("text",))
ok("label-empty", f"zcash:{ZS}?label=", [P(0, ZS, label="")], "Empty label is allowed by the grammar.", ("text",))
ok("label-allowed-delims", f"zcash:{ZS}?message=a!$'()*,;:@b", [P(0, ZS, message="a!$'()*,;:@b")], "qchar delimiters.", ("text",))
bad("label-bad-escape", f"zcash:{ZS}?label=%ZZ", "INVALID_PERCENT_ENCODING", "'%' must be followed by two hex digits.", ("text",))
bad("label-truncated-escape", f"zcash:{ZS}?label=ab%4", "INVALID_PERCENT_ENCODING", "Truncated escape.", ("text",))
bad("label-bad-utf8", f"zcash:{ZS}?label=%FF", "INVALID_UTF8", "Not UTF-8.", ("text",))
bad("label-equals", f"zcash:{ZS}?label=a=b", "INVALID_CHARACTER", "'=' is not a qchar.", ("text",))
bad("label-space", f"zcash:{ZS}?label=a b", "INVALID_CHARACTER", "Raw space is not allowed.", ("text",))
bad("label-slash", f"zcash:{ZS}?message=a/b", "INVALID_CHARACTER", "'/' is not a qchar.", ("text",))
bad("fragment", f"zcash:{ZS}?amount=1#x", "INVALID_CHARACTER", "No fragment in the grammar.", ("syntax",))
bad("name-starts-digit", f"zcash:{ZS}?1abc=2", "INVALID_PARAM_NAME", "Names start with a letter.", ("syntax",))
bad("name-underscore", f"zcash:{ZS}?a_b=2", "INVALID_PARAM_NAME", "'_' is not allowed in names.", ("syntax",))
ok("empty-params-between", f"zcash:{ZS}?amount=1&&message=hi", [P(0, ZS, "100000000", message="hi")], "Empty zcashparam is allowed.", ("syntax",))
ok("empty-query", f"zcash:{ZS}?", [P(0, ZS)], "'?' followed by nothing.", ("syntax",))
ok("address-only", f"zcash:{ZS}", [P(0, ZS)], "Bare address.", ("syntax",))
bad("not-zcash", f"bitcoin:{ZS}?amount=1", "NOT_ZCASH_URI", "Wrong scheme.", ("syntax",))
bad("path-bad-char", f"zcash:{ZS}-x?amount=1", "ADDRESS_SYNTAX", "Address is letters and digits only.", ("syntax",))
ok("scheme-uppercase", f"ZCASH:{ZS}?amount=1", [P(0, ZS, "100000000")], "URI schemes are case-insensitive (RFC 3986).", ("syntax",))
ok("key-uppercase", f"zcash:{ZS}?AMOUNT=1", [P(0, ZS, "100000000")],
   "ABNF string literals are case-insensitive (RFC 5234 2.3), so AMOUNT is amount; ignoring it would silently drop the amount.",
   ("syntax", "abnf-case"))
bad("key-case-duplicate", f"zcash:{ZS}?amount=1&Amount=2", "DUPLICATE_PARAM", "Same key in different case.", ("syntax", "abnf-case"))

# ---------------------------------------------------------------- addresses
ok("addr-t1", f"zcash:{T1}?amount=1", [P(0, T1, "100000000")], "Mainnet P2PKH.", ("address",))
ok("addr-t3", f"zcash:{T3}?amount=1", [P(0, T3, "100000000")], "Mainnet P2SH.", ("address",))
ok("addr-t2", f"zcash:{T2}?amount=1", [P(0, T2, "100000000")], "Testnet P2SH.", ("address",))
ok("addr-zs", f"zcash:{ZS}?amount=1", [P(0, ZS, "100000000")], "Mainnet Sapling.", ("address",))
ok("addr-tex", f"zcash:{TEX}?amount=1", [P(0, TEX, "100000000")], "ZIP 320 TEX address.", ("address",))
ok("addr-textest", f"zcash:{TEXTEST}?amount=1", [P(0, TEXTEST, "100000000")], "Testnet TEX.", ("address",))
ok("addr-ua-main", f"zcash:{U_PS}?amount=1", [P(0, U_PS, "100000000")], "Official ZIP 316 test-vector UA.", ("address", "unified"))
ok("addr-ua-test", f"zcash:{UTEST_SO}?amount=1", [P(0, UTEST_SO, "100000000")], "Testnet UA (Sapling+Orchard).", ("address", "unified"))
ok("addr-sapling-uppercase", f"zcash:{ZS.upper()}?amount=1", [P(0, ZS.upper(), "100000000")],
   "ZIP 173: an all-uppercase Bech32 string is valid (QR alphanumeric mode).", ("address", "uppercase"))
bad("addr-sapling-mixedcase", f"zcash:{ZS[:10].upper() + ZS[10:]}?amount=1", "INVALID_ADDRESS", "Mixed case Bech32.", ("address",))
bad("addr-t1-checksum", f"zcash:{corrupt(T1)}?amount=1", "INVALID_ADDRESS", "Base58Check checksum (typo).", ("address",))
bad("addr-zs-checksum", f"zcash:{corrupt(ZS)}?amount=1", "INVALID_ADDRESS", "Bech32 checksum (typo).", ("address",))
bad("addr-ua-checksum", f"zcash:{corrupt(U_PSO)}?amount=1", "INVALID_ADDRESS", "Bech32m checksum (typo).", ("address", "unified"))
bad("addr-sapling-bech32m", f"zcash:{ZS_BECH32M}?amount=1", "INVALID_ADDRESS", "Sapling must use Bech32, not Bech32m.", ("address",))
bad("addr-sprout", f"zcash:{SPROUT}?amount=1", "SPROUT_NOT_ALLOWED", "ZIP 321: Sprout MUST NOT be supported.", ("address",))
bad("addr-garbage", "zcash:hello?amount=1", "INVALID_ADDRESS", "Not an address.", ("address",))
bad("addr-btc", "zcash:bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq?amount=1", "INVALID_ADDRESS", "Bitcoin address.", ("address",))
bad("addr-ua-transparent-only", f"zcash:{U_ONLY_T}?amount=1", "INVALID_ADDRESS",
    "ZIP 316: a revision 0 UA must have a shielded receiver.", ("address", "unified"))
bad("addr-ua-p2pkh-and-p2sh", f"zcash:{U_BOTH_T}?amount=1", "INVALID_ADDRESS", "ZIP 316: not both P2PKH and P2SH.", ("address", "unified"))
bad("addr-ua-descending", f"zcash:{U_DESC}?amount=1", "INVALID_ADDRESS", "ZIP 316: items in ascending typecode order.", ("address", "unified"))
bad("addr-ua-wrong-padding", f"zcash:{UTEST_WRONGPAD}?amount=1", "INVALID_ADDRESS",
    "F4Jumble padding was made for 'u' but the HRP is 'utest'.", ("address", "unified"))
ok("addr-ua-rev2-tu-transparent", f"zcash:{TUTEST_T}?amount=1", [P(0, TUTEST_T, "100000000")],
   "ZIP 316 revision 2 (draft) 'tu' UA may be transparent-only.", ("address", "unified", "zip316-rev2"))
bad("addr-ua-rev2-tu-memo", f"zcash:{TUTEST_T}?memo=SGk", "MEMO_ON_TRANSPARENT",
    "A UA without shielded receivers cannot take a memo.", ("address", "unified", "zip316-rev2", "memo"))
bad("addr-ua-rev2-zu-transparent", f"zcash:{ZUTEST_T}?amount=1", "INVALID_ADDRESS",
    "ZIP 316 revision 2: 'zu' must not contain transparent receivers.", ("address", "unified", "zip316-rev2"))
bad("addr-mixed-networks", f"zcash:?address={T1}&amount=1&address.1={TM}&amount.1=1", "MIXED_NETWORKS",
    "Mainnet and testnet in one transaction.", ("address", "multi"))
bad("network-context-mismatch", f"zcash:{T1}?amount=1", "NETWORK_MISMATCH",
    "A testnet wallet must reject a mainnet address.", ("address", "network-context"), network="test")
ok("network-context-match", f"zcash:{TM}?amount=1", [P(0, TM, "100000000")],
   "A testnet wallet accepts a testnet address.", ("address", "network-context"), network="test")

# ---------------------------------------------------------------- custom assets with real addresses
ok("asset-ua-orchard", f"zcash:{UTEST_SO}?req-asset={ASSET_10055}",
   [P(0, UTEST_SO, asset={"version": 0, "value": "10055", "asset_id_hex": ASSET_ID.hex()})],
   "req-asset to a UA with an Orchard receiver.", ("asset",))
bad("asset-ua-no-orchard", f"zcash:{UTEST_S}?req-asset={ASSET_10055}", "ASSET_REQUIRES_ORCHARD",
    "UA without Orchard receiver.", ("asset",))
bad("asset-sapling", f"zcash:{ZS}?req-asset={ASSET_10055}", "ASSET_REQUIRES_ORCHARD", "Sapling address.", ("asset",))
bad("asset-with-amount", f"zcash:{UTEST_SO}?amount=1&req-asset={ASSET_10055}", "AMOUNT_WITH_ASSET",
    "amount and req-asset are mutually exclusive.", ("asset",))
bad("asset-version-1", f"zcash:{UTEST_SO}?req-asset={ASSET_V1}", "ASSET_UNSUPPORTED_VERSION", "Unknown version byte.", ("asset",))
bad("asset-short", f"zcash:{UTEST_SO}?req-asset={ASSET_SHORT}", "INVALID_ASSET", "74 bytes instead of 75.", ("asset",))
bad("asset-valueless", f"zcash:{UTEST_SO}?req-asset", "VALUELESS_PARAM", "req-asset without value.", ("asset",))

ids = [v["id"] for v in V]
assert len(ids) == len(set(ids)), "duplicate ids"

doc = {
    "name": "zip321-kit conformance vectors",
    "spec": "https://zips.z.cash/zip-0321",
    "format": 1,
    "adapter_protocol": (
        "The runner starts the adapter once per vector, writes the URI to its stdin (UTF-8, no newline) and "
        "reads one JSON object from stdout: {\"ok\": true, \"payments\": [...]} or {\"ok\": false, \"error\": \"CODE\"}. "
        "If the vector has a 'network' field, it is passed in the environment variable ZIP321_NETWORK "
        "(main|test|regtest). Payment fields compared when present: index, address, amount_zat (decimal string), "
        "memo_hex, label, message, asset, other_params."
    ),
    "tags": {
        "placeholder-address": "Uses the ZIP's placeholder Unified Addresses (invalid checksums). Skipped unless the "
                               "parser runs without address validation.",
        "abnf-case": "Relies on case-insensitive parameter names (RFC 5234 section 2.3).",
        "zip316-rev2": "Uses ZIP 316 revision 2 (draft) address prefixes.",
        "network-context": "Needs ZIP321_NETWORK support in the adapter.",
        "erratum": "Disagrees with a label in the ZIP text; see 'why'.",
    },
    "count": len(V),
    "vectors": V,
}
out = ROOT / "zip321" / "vectors" / "zip321-vectors.json"
out.parent.mkdir(exist_ok=True)
out.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
print(f"wrote {len(V)} vectors to {out}")

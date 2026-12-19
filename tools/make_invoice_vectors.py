"""Generate zip321/vectors/invoice-vectors.json (link vs. invoice comparison cases).

The expected finding codes are written by hand below; the script only computes
addresses (with the encoders checked against the official vectors in tests/)
and builds the links by string concatenation, not with the library's builder.
Run:  python tools/make_invoice_vectors.py [--check]
"""

from __future__ import annotations

import base64
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from zip321.address import encode_sapling, encode_tex, encode_transparent, encode_unified  # noqa: E402
from zip321.encoding import base58check_decode  # noqa: E402

OUT = ROOT / "zip321" / "vectors" / "invoice-vectors.json"


def h(tag: str, n: int) -> bytes:
    return hashlib.sha512(tag.encode()).digest()[:n]


# --- addresses (testnet unless noted) -----------------------------------------
TM = "tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU"  # ZIP 321 example, merchant's transparent address
T1_MAIN = "t1VmmGiyjVNeCjxDZzg7vZmd99WyzVby9yC"  # mainnet
ZS = "ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez"  # ZIP 321 example
TB = encode_transparent("p2pkh", "test", h("courier", 20))  # a second honest recipient
TX = encode_transparent("p2pkh", "test", h("attacker", 20))  # someone who is not on the invoice
SAP_M, ORC_M, ORC_X = h("merchant sapling", 43), h("merchant orchard", 43), h("attacker orchard", 43)
UA_M = encode_unified("utest", {2: SAP_M, 3: ORC_M})  # merchant's Unified Address
UA_X = encode_unified("utest", {2: SAP_M, 3: ORC_X})  # merchant's Sapling receiver + attacker's Orchard receiver
ZS_M = encode_sapling("test", SAP_M)  # the Sapling receiver of UA_M on its own
TEX_TM = encode_tex("test", base58check_decode(TM)[2:])  # TEX form of TM's key hash


def memo(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def inv(*payments, network="test"):
    return {"network": network, "payments": [dict(p) for p in payments]}


def P(address, amount=None, **kw):
    d = {"address": address}
    if amount is not None:
        d["amount"] = amount
    d.update(kw)
    return d


VECTORS = [
    ("match-single", f"zcash:{TM}?amount=1", inv(P(TM, "1")), ["ALL_MATCH", "MATCH"],
     "One payment, same address and amount."),
    ("match-multi-reordered", f"zcash:?address.1={TB}&amount.1=0.25&address.2={UA_M}&amount.2=1.5", inv(P(UA_M, "1.5"), P(TB, "0.25")),
     ["ALL_MATCH", "MATCH", "MATCH"], "The link lists the recipients in another order; order does not matter."),
    ("match-uppercase-qr", f"zcash:{ZS.upper()}?amount=0.5", inv(P(ZS, "0.5")), ["ALL_MATCH", "MATCH"],
     "QR codes use the upper-case form of a Bech32 address; it decodes to the same bytes, so it is the same address."),
    ("match-memo-label", f"zcash:{ZS}?amount=0.1&memo={memo('Order 42')}&label=Coffee%20%26%20cake",
     inv(P(ZS, "0.1", memo="Order 42", label="Coffee & cake")), ["ALL_MATCH", "MATCH"],
     "Memo compared as bytes after base64url decoding, label after percent-decoding."),
    ("extra-recipient-same-total", f"zcash:?address={TM}&amount=0.9&address.1={TX}&amount.1=0.1", inv(P(TM, "1")),
     ["AMOUNT_DIFFERS", "EXTRA_RECIPIENT", "SAME_TOTAL_DIFFERENT_SPLIT"],
     "A swapped QR keeps the 1 ZEC total but sends 0.1 ZEC to a recipient who is not on the invoice."),
    ("amount-moved-between-recipients", f"zcash:?address={TM}&amount=2&address.1={TB}&amount.1=1", inv(P(TM, "1"), P(TB, "2")),
     ["AMOUNT_DIFFERS", "AMOUNT_DIFFERS", "SAME_TOTAL_DIFFERENT_SPLIT"],
     "Same recipients, same total, but 1 ZEC moved from one recipient to the other."),
    ("address-swapped-same-amount", f"zcash:{TX}?amount=1", inv(P(TM, "1")), ["ADDRESS_DIFFERS", "SAME_TOTAL_DIFFERENT_SPLIT"],
     "The classic swap: same amount, another address."),
    ("missing-recipient", f"zcash:{TM}?amount=1", inv(P(TM, "1"), P(TB, "0.2")), ["MATCH", "MISSING_RECIPIENT", "TOTAL_DIFFERS"],
     "The link drops one invoice line."),
    ("amount-differs", f"zcash:{TM}?amount=10", inv(P(TM, "1")), ["AMOUNT_DIFFERS", "AMOUNT_DECIMAL_SHIFT", "TOTAL_DIFFERS"],
     "Same address, ten times the amount."),
    ("missing-zero", f"zcash:{TM}?amount=0.012", inv(P(TM, "0.0012")), ["AMOUNT_DIFFERS", "AMOUNT_DECIMAL_SHIFT", "TOTAL_DIFFERS"],
     "A zero dropped after the decimal point: 0.012 instead of 0.0012 asks ten times more. Reported as a misplaced decimal point."),
    ("extra-zero", f"zcash:{TM}?amount=0.00012", inv(P(TM, "0.12")), ["AMOUNT_DIFFERS", "AMOUNT_DECIMAL_SHIFT", "TOTAL_DIFFERS"],
     "Extra zeros after the decimal point: 0.00012 instead of 0.12 asks a thousand times less."),
    ("amount-differs-not-a-shift", f"zcash:{TM}?amount=0.0024", inv(P(TM, "0.0012")), ["AMOUNT_DIFFERS", "TOTAL_DIFFERS"],
     "Twice the amount is a plain difference, not a misplaced decimal point."),
    ("amount-missing-in-link", f"zcash:{TM}", inv(P(TM, "1")), ["AMOUNT_MISSING"],
     "The link has no amount, so the payer would type it; no total can be compared."),
    ("memo-differs", f"zcash:{ZS}?amount=0.1&memo={memo('Order 43')}", inv(P(ZS, "0.1", memo="Order 42")), ["MEMO_DIFFERS"],
     "Money goes to the right place, but the order reference is wrong."),
    ("memo-missing-in-link", f"zcash:{ZS}?amount=0.1", inv(P(ZS, "0.1", memo="Order 42")), ["MEMO_DIFFERS"],
     "The invoice asks for a memo, the link has none."),
    ("label-differs", f"zcash:{ZS}?amount=0.1&label=Coffee%20shop%20(new%20address)", inv(P(ZS, "0.1", label="Coffee shop")),
     ["LABEL_DIFFERS"], "The label is what the payer sees; a different label is reported."),
    ("percent-trap-amount", f"zcash:{TM}?amount=1%30", inv(P(TM, "1")), ["LINK_INVALID"],
     "amount=1%30 reads as 1 to a person and as 10 to a parser that decodes % first; the strict parser refuses the link."),
    ("duplicate-amount", f"zcash:{TM}?amount=1&amount=10", inv(P(TM, "1")), ["LINK_INVALID"],
     "Two amounts for one payment: which one would the wallet use? The link is refused."),
    ("network-differs", f"zcash:{T1_MAIN}?amount=1", inv(P(TM, "1")),
     ["NETWORK_DIFFERS", "ADDRESS_DIFFERS", "SAME_TOTAL_DIFFERENT_SPLIT"],
     "The invoice is on testnet, the link pays a mainnet address."),
    ("ua-vs-own-sapling-receiver", f"zcash:{ZS_M}?amount=1", inv(P(UA_M, "1")),
     ["ADDRESS_DIFFERS", "SHARES_RECEIVER", "SAME_TOTAL_DIFFERENT_SPLIT"],
     "The link pays the Sapling receiver taken out of the invoiced Unified Address. Probably the same person, but not the "
     "address on the invoice, so it is reported."),
    ("ua-with-attacker-orchard", f"zcash:{UA_X}?amount=1", inv(P(UA_M, "1")),
     ["ADDRESS_DIFFERS", "SHARES_RECEIVER", "SAME_TOTAL_DIFFERENT_SPLIT"],
     "A Unified Address built from the merchant's Sapling receiver and an attacker's Orchard receiver. A wallet that "
     "prefers Orchard pays the attacker; treating 'shares a receiver' as 'same address' would let it through."),
    ("tex-vs-transparent", f"zcash:{TEX_TM}?amount=1", inv(P(TM, "1")),
     ["ADDRESS_DIFFERS", "SHARES_RECEIVER", "SAME_TOTAL_DIFFERENT_SPLIT"],
     "The TEX form of the same key hash: same key, but a TEX address must be paid from transparent funds only (ZIP 320)."),
    ("invoice-twice-link-merged", f"zcash:{TM}?amount=2", inv(P(TM, "1"), P(TM, "1")),
     ["AMOUNT_DIFFERS", "MISSING_RECIPIENT", "SAME_TOTAL_DIFFERENT_SPLIT"],
     "Two invoice lines to one address, the link merges them into one payment."),
]


def render() -> str:
    doc = {
        "name": "zip321-kit invoice comparison vectors",
        "format": 1,
        "about": "uri: the payment link; invoice: the trusted invoice; expect: finding codes in order "
        "(python -m zip321 check-invoice --json lists them the same way).",
        "vectors": [
            {"id": i, "uri": u, "invoice": v, "expect": e, "ok": e[:1] == ["ALL_MATCH"], "why": w} for i, u, v, e, w in VECTORS
        ],
    }
    return json.dumps(doc, ensure_ascii=False, indent=1) + "\n"


def main() -> int:
    text = render()
    if "--check" in sys.argv:
        return 0 if OUT.exists() and OUT.read_text(encoding="utf-8") == text else 1
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {OUT.relative_to(ROOT)} ({len(VECTORS)} vectors)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

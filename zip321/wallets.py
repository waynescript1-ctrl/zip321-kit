"""How real wallets handle a ZIP 321 link: notes that are not ZIP rules but change what the payer sees.

The data is from appliedzcash.com (text CC0 1.0), "Batch payouts" and "Payment links". Rows marked
``tested`` were tested in November 2026 per appliedzcash.com; rows marked ``source-only`` come from
the wallet's source code or changelog, as that page states. docs/WALLET_BEHAVIOR.md shows the same
table; a test keeps the two in step.

``wallet_notes(req, uri)`` gives, for one parsed link:

* ``WALLET_HIDDEN_PAYMENT`` (several payments): Zodl Android 3.19.0 to 3.21.2 shows payment 1 for
  review but signs and sends all of them, so the payer pays more than the screen shows;
* ``WALLET_MULTI_PAYMENT`` (several payments): wallets that read payment 1 only, refuse the link,
  or leave the recipient empty;
* ``WALLET_ADDRESS_PARAM`` (no address after ``zcash:``): wallets that ignore the ``address``
  parameter or refuse a link without an address in the path;
* ``WALLET_MEMO_BYTES``: a memo that is not one line of printable ASCII; some wallets change
  binary memos and control characters.
"""

from __future__ import annotations

from dataclasses import dataclass

from .uri import PaymentRequest

SOURCE = "https://appliedzcash.com/patterns/batch-payouts/reference/"
SOURCE_LINKS = "https://appliedzcash.com/basics/payment-links/reference/"
ATTRIBUTION = "tested Nov 2026 per appliedzcash.com (CC0); source-only rows come from source code and changelogs"

# Behaviour of a wallet given a URI with several payments (and, for empty_recipient / refuses
# without a path address, a URI whose address is only in the ``address`` parameter).
ACCEPTS, PARTIAL, HIDDEN, REFUSES, EMPTY, NO_ZIP321 = "accepts", "partial", "hidden_payment", "refuses", "empty_recipient", "no_zip321"

WALLETS: list[dict] = [
    {"wallet": "Zkool", "version": "6.35.0", "evidence": "tested", "behavior": ACCEPTS,
     "note": "shows each payment's address, amount and memo"},
    {"wallet": "Zingo PC", "version": "2.0.29", "evidence": "tested", "behavior": ACCEPTS,
     "note": "shows each payment and the total"},
    {"wallet": "Zingo mobile", "version": "2.1.1", "evidence": "tested", "behavior": PARTIAL,
     "note": "reads payment 1 only"},
    {"wallet": "Zingo mobile", "version": "3.1.0", "evidence": "source-only", "behavior": PARTIAL,
     "note": "same code as 2.1.1"},
    {"wallet": "Vizor", "version": "0.0.65", "evidence": "tested", "behavior": PARTIAL,
     "note": "reads payment 1 only"},
    {"wallet": "Vizor", "version": "0.0.67", "evidence": "source-only", "behavior": REFUSES,
     "note": "refuses multi-payment URIs"},
    {"wallet": "Zodl Android", "version": "3.19.0-3.21.2", "evidence": "source-only", "behavior": HIDDEN,
     "note": "shows payment 1 for review, but signs and sends all payments (changelog)"},
    {"wallet": "Zodl Android", "version": "3.22.0", "evidence": "source-only", "behavior": REFUSES,
     "note": "refuses multi-payment URIs"},
    {"wallet": "Zafu", "version": "29.11.0 (extension)", "evidence": "source-only", "behavior": REFUSES,
     "note": "pays one address at a time"},
    {"wallet": "Veylor", "version": "Android 1.0.8, desktop 0.9.6", "evidence": "source-only", "behavior": REFUSES,
     "note": "keeps only payment 1's address, no amount"},
    {"wallet": "Cake Wallet", "version": "6.6.1", "evidence": "source-only", "behavior": PARTIAL,
     "note": "reads address and amount of payment 1; ignores its memo and the rest"},
    {"wallet": "Unstoppable", "version": "Android 0.53.2, iOS 0.53", "evidence": "source-only", "behavior": EMPTY,
     "note": "ignores the address parameter; Android fills only payment 1's amount", "address_param": "ignored"},
    {"wallet": "Zipher", "version": "1.16.0", "evidence": "source-only", "behavior": EMPTY,
     "note": "empty recipient like Unstoppable; shows payment 1's memo as base64 text", "address_param": "ignored"},
    {"wallet": "Edge", "version": "4.53.1", "evidence": "source-only", "behavior": REFUSES,
     "note": "refuses ZIP 321 URIs without an address in the path; no multi-payment check", "address_param": "refused"},
    {"wallet": "Zallet", "version": "0.1.0-beta.4", "evidence": "source-only", "behavior": NO_ZIP321,
     "note": "reads no ZIP 321 URIs; z_sendmany takes a JSON recipient list"},
]
for _row in WALLETS:
    _row["source"] = SOURCE

# Statements without a wallet name (payment-links page).
GENERAL = {
    "memo": ("Some wallets change binary memos and control characters. Use one line of printable ASCII.", SOURCE_LINKS),
    "amount": ("Some wallets let the payer change the amount: compare the value received with the order.", SOURCE_LINKS),
    "multi": ("Some wallets refuse a request with a second payment or a zero amount; others pay only the first "
              "payment and show no error.", SOURCE_LINKS),
}

CODES = ("WALLET_HIDDEN_PAYMENT", "WALLET_MULTI_PAYMENT", "WALLET_ADDRESS_PARAM", "WALLET_MEMO_BYTES")
TEXTS = {
    "WALLET_HIDDEN_PAYMENT": "a wallet may show only payment 1 for review but send every payment",
    "WALLET_MULTI_PAYMENT": "several wallets read only payment 1, refuse the link, or leave the recipient empty",
    "WALLET_ADDRESS_PARAM": "the address is only in the 'address' parameter; some wallets ignore it or refuse the link",
    "WALLET_MEMO_BYTES": "the memo is not one line of printable ASCII; some wallets change such bytes",
}


@dataclass(frozen=True)
class WalletNote:
    code: str
    param: str | None
    detail: str

    @property
    def text(self) -> str:
        return TEXTS[self.code]

    def to_json(self) -> dict:
        return {"code": self.code, "param": self.param, "text": self.text, "detail": self.detail,
                "source": SOURCE_LINKS if self.code == "WALLET_MEMO_BYTES" else SOURCE, "attribution": ATTRIBUTION}


def _names(rows) -> str:
    return ", ".join(f"{r['wallet']} {r['version']} ({r['evidence']})" for r in rows)


def _zec(zat: int) -> str:
    whole, frac = divmod(zat, 100_000_000)
    frac_s = f"{frac:08d}".rstrip("0")
    return f"{whole}.{frac_s}" if frac_s else str(whole)


def _by(behavior: str) -> list[dict]:
    return [r for r in WALLETS if r["behavior"] == behavior]


def memo_issue(memo: bytes) -> str | None:
    """Why ``memo`` is not one line of printable ASCII (0x20-0x7E), or None."""
    if all(0x20 <= b <= 0x7E for b in memo):
        return None
    try:
        text = memo.decode("utf-8")
    except UnicodeDecodeError:
        return "binary (not UTF-8)"
    if any(c in "\r\n" for c in text):
        return "more than one line"
    if any(ord(c) < 0x20 or ord(c) == 0x7F for c in text):
        return "control characters"
    return "non-ASCII characters"


def wallet_notes(req: PaymentRequest, uri: str) -> list[WalletNote]:
    out: list[WalletNote] = []
    n = len(req.payments)
    if n > 1:
        hidden = _by(HIDDEN)
        out.append(WalletNote("WALLET_HIDDEN_PAYMENT", None,
                              f"{_names(hidden)}: shows payment 1 for review, but signs and sends all {n} payments "
                              f"(total {_zec(req.total_zat)} ZEC); confirm the total, not the first amount"))
        parts = [f"payment 1 only: {_names(_by(PARTIAL))}", f"refused: {_names(_by(REFUSES))}",
                 f"empty recipient: {_names(_by(EMPTY))}", f"accepted: {_names(_by(ACCEPTS))}"]
        out.append(WalletNote("WALLET_MULTI_PAYMENT", None, "; ".join(parts)))
    head = uri.strip().partition("?")[0]
    if head[len("zcash:"):] == "":
        ignored = [r for r in WALLETS if r.get("address_param") == "ignored"]
        refused = [r for r in WALLETS if r.get("address_param") == "refused"]
        fix = "put the address right after 'zcash:'" if n == 1 else "put payment 0's address right after 'zcash:'"
        out.append(WalletNote("WALLET_ADDRESS_PARAM", "address",
                              f"ignore 'address' (empty recipient): {_names(ignored)}; refuse: {_names(refused)}; {fix}"))
    for p in req.payments:
        if p.memo is None:
            continue
        why = memo_issue(p.memo)
        if why:
            out.append(WalletNote("WALLET_MEMO_BYTES", "memo" + ("" if p.index == 0 else f".{p.index}"),
                                  f"{why}; {GENERAL['memo'][0]}"))
    return out


__all__ = ["ATTRIBUTION", "CODES", "GENERAL", "SOURCE", "SOURCE_LINKS", "TEXTS", "WALLETS", "WalletNote",
           "memo_issue", "wallet_notes"]

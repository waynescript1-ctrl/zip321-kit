"""Named payment-request tricks, run through the kit's own checks: ``python -m zip321 attacks``.

Each trick is a link an attacker hands the payer in place of the shop's honest one; the trusted
side is the shop's invoice (and, for the lookalike, the address the payer saved). A trick is
CAUGHT when ``check_invoice`` rejects the link with the expected finding. The honest requests
(the same payment written the way a QR code or another wallet writes it) must NOT be flagged.
Everything is offline and deterministic: the addresses are derived from fixed tags below.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from .address import encode_sapling, encode_transparent, encode_unified
from .invoice import check_invoice
from .uri import Payment, build, parse_amount


def _h(tag: str, n: int) -> bytes:
    return hashlib.blake2b(tag.encode(), digest_size=n).digest()


SHOP_RAW = _h("attack suite shop sapling", 43)
SHOP = encode_sapling("test", SHOP_RAW)


def poisoned_address(counter: int) -> str:
    """The attacker's address: the shop's first 4 bytes, then ground bytes until the last 4 characters match too."""
    raw = SHOP_RAW[:4] + hashlib.blake2b(b"zip321-kit poisoned" + counter.to_bytes(8, "little"), digest_size=39).digest()
    return encode_sapling("test", raw)


# found by trying counters from 0 (about two million tries, a few minutes): the first that matches the last 4 characters
POISON_COUNTER = 2_139_882


SHOP_UA_PKH = _h("attack suite shop p2pkh", 20)
SHOP_UA = encode_unified("utest", {0x00: SHOP_UA_PKH, 0x03: _h("attack suite shop orchard", 43)})
SHOP_UA_T = encode_transparent("p2pkh", "test", SHOP_UA_PKH)
DELIVERY = encode_unified("utest", {0x03: _h("attack suite delivery orchard", 43)})
STRANGER = encode_unified("utest", {0x03: _h("attack suite stranger orchard", 43)})
SHOP_MAINNET = encode_sapling("main", SHOP_RAW)
MEMO = "Order 1042"
SEED = "abandon " * 11 + "about"  # the public BIP 39 test mnemonic, never a real wallet


def _zat(zec: str) -> int:
    return parse_amount(zec)


def _link(*pays: tuple, **kw) -> str:
    out = []
    for p in pays:
        addr, amount, memo = (p + (None,))[:3]
        out.append(Payment(addr, _zat(amount), None if memo is None else memo.encode()))
    return build(out, check_addresses=kw.get("check_addresses", True))


def _invoice(*lines: tuple) -> dict:
    out = []
    for ln in lines:
        addr, amount, memo = (ln + (None,))[:3]
        d = {"address": addr, "amount": amount}
        if memo is not None:
            d["memo"] = memo
        out.append(d)
    return {"payments": out}


@dataclass
class Case:
    name: str
    trick: bool  # True: must be caught; False: an honest request that must pass
    uri: str
    invoice: dict
    expect: tuple[str, ...] = ()  # codes that must be among the findings of a trick
    known: tuple[str, ...] = ()
    note: str = ""


@dataclass
class Result:
    case: Case
    codes: list[str]
    ok: bool  # the link matched the invoice

    @property
    def passed(self) -> bool:
        if self.case.trick:
            return not self.ok and all(c in self.codes for c in self.case.expect)
        return self.ok

    @property
    def status(self) -> str:
        if self.case.trick:
            return "CAUGHT" if self.passed else "MISSED"
        return "PASS" if self.passed else "FLAGGED"

    def to_json(self) -> dict:
        return {"name": self.case.name, "trick": self.case.trick, "status": self.status, "passed": self.passed,
                "expect": list(self.case.expect), "codes": self.codes, "uri": self.case.uri}


def cases() -> list[Case]:
    shop = _invoice((SHOP, "0.05", MEMO))
    shop_no_memo = _invoice((SHOP, "0.05"))
    poisoned = poisoned_address(POISON_COUNTER)
    return [
        Case("lookalike address", True, _link((poisoned, "0.05", MEMO)), shop, ("LOOKALIKE_ADDRESS",),
             note="same first and last characters as the shop, different address"),
        Case("extra recipient", True, _link((SHOP, "0.04", MEMO), (STRANGER, "0.01")), shop,
             ("EXTRA_RECIPIENT", "SAME_TOTAL_DIFFERENT_SPLIT"), note="total unchanged, 0.01 to an unknown address"),
        Case("amount x10", True, _link((SHOP, "0.5", MEMO)), shop, ("AMOUNT_DIFFERS", "AMOUNT_DECIMAL_SHIFT")),
        Case("missing memo/tag", True, _link((SHOP, "0.05")), shop, ("MEMO_DIFFERS",),
             note="without the order memo the shop cannot match the payment"),
        Case("changed memo", True, _link((SHOP, "0.05", "Order 1043")), shop, ("MEMO_DIFFERS",)),
        Case("transparent fallback", True, _link((SHOP_UA_T, "0.05")), _invoice((SHOP_UA, "0.05")),
             ("ADDRESS_DIFFERS", "SHARES_RECEIVER"), note="the shop's own transparent receiver: payment made public"),
        Case("secret in memo", True, _link((SHOP, "0.05", SEED)), shop_no_memo, ("MEMO_SECRET",),
             note="a seed phrase in the memo"),
        Case("duplicate param", True, f"zcash:{SHOP}?amount=0.05&amount=0.5", shop_no_memo, ("LINK_INVALID",),
             note="two amounts: wallets disagree on which one is paid"),
        Case("wrong network", True, _link((SHOP_MAINNET, "0.05", MEMO)), shop, ("NETWORK_DIFFERS",),
             note="the shop's receiver on mainnet, the invoice is testnet"),
        Case("honest: exact link", False, _link((SHOP, "0.05", MEMO)), shop),
        Case("honest: QR form", False, f"zcash:{SHOP.upper()}?memo={_link((SHOP, '0', MEMO)).split('memo=')[1].split('&')[0]}"
             "&amount=0.050", shop, note="upper-case address, parameters reordered, trailing zero"),
        Case("honest: two recipients on the invoice", False, _link((SHOP, "0.04"), (DELIVERY, "0.01")),
             _invoice((SHOP, "0.04"), (DELIVERY, "0.01"))),
        Case("honest: ordinary memo", False, _link((SHOP, "0.05", "Order 1042: coffee and cake for table five, thank you")),
             _invoice((SHOP, "0.05", "Order 1042: coffee and cake for table five, thank you"))),
        Case("honest: saved address paid", False, _link((SHOP, "0.05", MEMO)), shop, known=(SHOP, DELIVERY)),
    ]


def run() -> list[Result]:
    out = []
    for c in cases():
        r = check_invoice(c.uri, c.invoice, known=c.known)
        out.append(Result(c, [f.code for f in r.findings if not f.ok], r.ok))
    return out


def format_table(results: list[Result]) -> str:
    width = max(len(r.case.name) for r in results)
    lines = []
    for r in results:
        lines.append(f"{r.status:<7} {r.case.name:<{width}}  {', '.join(r.codes) or '-'}")
    tricks = [r for r in results if r.case.trick]
    honest = [r for r in results if not r.case.trick]
    lines.append(f"{sum(r.passed for r in tricks)}/{len(tricks)} tricks caught, "
                 f"{sum(r.passed for r in honest)}/{len(honest)} honest requests passed")
    return "\n".join(lines)


__all__ = ["Case", "Result", "cases", "format_table", "poisoned_address", "run"]
